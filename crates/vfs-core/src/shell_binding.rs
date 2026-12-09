//! The shell's machine for Python: `ShellMachine` runs one line inside the
//! machine's WebAssembly module, asks its host through the requests each
//! `step` returns, and is given the replies on the next.
//!
//! The runtime is the wall around the line. It counts every instruction the
//! module executes against the line's fuel, holds its memory under a hard
//! limit, ends a slice that runs past the deadline or a cancel within one
//! epoch tick, and turns a fault in the machine (a panic, a stack overflow)
//! into a trap that ends this line and nothing else. Each line runs in a
//! fresh instance, so a line's fuel is a function of the line and its
//! replies. A slice runs with the interpreter lock released.

use std::sync::atomic::{AtomicBool, AtomicPtr, AtomicU64, Ordering};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Duration, Instant};

use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict};
use shell::machine::{
    Config, Entry, EntryKind, HostError, Limits, ProgramKind, Reply, Request, Stream, WriteMode,
};
use shell_wasm::wire::{self, StartField, WireStatus};
use wasmtime::{
    Caller, Engine, Linker, Memory, Module, ResourceLimiter, Store, Trap, TypedFunc, UpdateDeadline,
};

/// The machine as a WebAssembly module, built by this crate's build script.
const MODULE: &[u8] = include_bytes!(concat!(env!("OUT_DIR"), "/shell.wasm"));

/// Instructions a line may execute: about five seconds of the machine's work, measured on a
/// call-heavy line (50 billion took 12 seconds); a byte across the boundary costs about 270.
pub const FUEL: u64 = 20_000_000_000;
/// Instructions between two returns from `step` when nothing is asked: about a millisecond.
pub const FUEL_SLICE: u64 = 10_000_000;
/// Bytes of linear memory an instance may grow to: the machine's own count, with room for its allocator.
pub const MODULE_MEMORY_BYTES: usize = 256 << 20;
/// Bytes of native stack the module's own frames may take before the call traps.
const WASM_STACK_BYTES: usize = 4 << 20;
/// How often the epoch advances; a deadline or a cancel is seen within one tick.
const EPOCH_TICK: Duration = Duration::from_millis(10);

/// The status a line exits with when its deadline passes, as `timeout` exits.
const DEADLINE_STATUS: i32 = 124;
const BUDGET_STATUS: i32 = 137;
const CANCELLED_STATUS: i32 = 130;

/// Every budget a line runs under by name, at its default: the machine's, the module's and its fuel.
pub fn default_budgets() -> Vec<(&'static str, u64)> {
    let limits = Limits::default();
    let size = |v: usize| u64::try_from(v).unwrap_or(u64::MAX);
    vec![
        ("memory_bytes", size(limits.memory_bytes)),
        ("loop_iterations", limits.loop_iterations),
        ("function_depth", u64::from(limits.function_depth)),
        ("nesting", u64::from(limits.nesting)),
        ("slice", limits.slice),
        ("output_bytes", limits.output_bytes),
        ("verb_calls", limits.verb_calls),
        ("source_bytes", size(limits.parse.source_bytes)),
        ("tokens", u64::from(limits.parse.tokens)),
        ("depth", u64::from(limits.parse.depth)),
        ("pipeline_stages", u64::from(limits.parse.pipeline_stages)),
        ("fuel_slice", FUEL_SLICE),
        ("module_memory_bytes", size(MODULE_MEMORY_BYTES)),
        ("fuel", FUEL),
    ]
}

type StepTuple<'py> = (
    Vec<(u8, Bound<'py, PyBytes>)>,
    Vec<(String, &'static str, Bound<'py, PyDict>)>,
    (&'static str, i32, Option<String>),
    Vec<Vec<i32>>,
);

/// One line of bash, run over requests its Python host answers.
#[pyclass(frozen, module = "vfs._native")]
pub struct ShellMachine {
    /// The process that made the machine: a forked child never steps its parent's instance.
    pid: u32,
    instance: Mutex<Option<Instance>>,
    cancelled: Arc<AtomicBool>,
    memory_used: AtomicU64,
    fuel_used: AtomicU64,
}

#[pymethods]
impl ShellMachine {
    /// Parse `source` and make a machine ready to run it. A line that does not
    /// parse raises `ValueError(kind, message, fields)`, `fields` a dict of what its kind
    /// carries (its place, what was expected, a refused construct), empty for a line a
    /// budget (`budget`), the deadline (`timeout`) or a fault (`internal`) stopped at its start; `fuel` is the
    /// line's instructions and `deadline` the seconds it may run in all; `host_programs` are
    /// the program names the host resolves at each start, as `programs` are the library's.
    #[new]
    #[pyo3(signature = (source, *, env, cwd, name, args, stdin, programs, pid, host_programs=Vec::new(), limits=None, fuel=None, deadline=None))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        py: Python<'_>,
        source: &str,
        env: Vec<(String, String)>,
        cwd: String,
        name: String,
        args: Vec<String>,
        stdin: Vec<u8>,
        programs: Vec<String>,
        pid: u32,
        host_programs: Vec<String>,
        limits: Option<std::collections::HashMap<String, u64>>,
        fuel: Option<u64>,
        deadline: Option<f64>,
    ) -> PyResult<Self> {
        let config = Config {
            env,
            cwd,
            name,
            args,
            stdin,
            programs: programs
                .into_iter()
                .map(|p| (p, ProgramKind::Library))
                .chain(host_programs.into_iter().map(|p| (p, ProgramKind::Host)))
                .collect(),
            pid,
            limits: limits_from(limits.as_ref()),
        };
        let start = wire::encode_start(source, &config);
        let cancelled = Arc::new(AtomicBool::new(false));
        let fuel = fuel.unwrap_or(FUEL);
        let slice = limits
            .as_ref()
            .and_then(|l| l.get("fuel_slice").copied())
            .unwrap_or(FUEL_SLICE);
        let memory = limits
            .as_ref()
            .and_then(|l| l.get("module_memory_bytes").copied())
            .map_or(MODULE_MEMORY_BYTES, |v| {
                usize::try_from(v).unwrap_or(usize::MAX)
            });
        // A deadline past what an instant can hold is no deadline at all.
        let deadline = deadline.and_then(|seconds| {
            Duration::try_from_secs_f64(seconds.max(0.0))
                .ok()
                .and_then(|left| Instant::now().checked_add(left))
        });
        // A deadline already past refuses the line before any instance is made.
        if deadline.is_some_and(|at| Instant::now() >= at) {
            return Err(PyValueError::new_err((
                "timeout",
                "Deadline",
                PyDict::new(py).unbind(),
            )));
        }
        let watched = Arc::clone(&cancelled);
        let (instance, answer) = py
            .detach(move || {
                on_slice_thread(move || -> Result<(Instance, String), Ended> {
                    let mut instance = Instance::new(fuel, slice, memory, deadline, watched)?;
                    let answer = instance.call(Export::Start, start.as_bytes())?;
                    Ok((instance, answer))
                })
                .and_then(|started| started)
            })
            .map_err(|Ended(message, status)| {
                let kind = match status {
                    BUDGET_STATUS => "budget",
                    DEADLINE_STATUS => "timeout",
                    _ => "internal",
                };
                PyValueError::new_err((kind, message, PyDict::new(py).unbind()))
            })?;
        if let Err(refusal) = wire::decode_started(&answer) {
            let fields = PyDict::new(py);
            for (name, field) in refusal.fields {
                match field {
                    StartField::Count(count) => fields.set_item(name, count)?,
                    StartField::Flag(flag) => fields.set_item(name, flag)?,
                    StartField::Text(text) => fields.set_item(name, text)?,
                    StartField::Texts(texts) => fields.set_item(name, texts)?,
                }
            }
            return Err(PyValueError::new_err((
                refusal.kind,
                refusal.message,
                fields.unbind(),
            )));
        }
        let used = instance.fuel_used();
        Ok(ShellMachine {
            pid: std::process::id(),
            instance: Mutex::new(Some(instance)),
            cancelled,
            memory_used: AtomicU64::new(0),
            fuel_used: AtomicU64::new(used),
        })
    }

    /// Give the replies to what the last step asked, and run on. Returns the
    /// output, the requests, the status: `("running", 0, None)`,
    /// `("done", status, None)` or `("ended", status, reason)`, and the
    /// `PIPESTATUS` of each top-level pipeline that ended in this step.
    fn step<'py>(
        &self,
        py: Python<'py>,
        replies: Vec<(String, String, Bound<'py, PyAny>)>,
    ) -> PyResult<StepTuple<'py>> {
        let mut decoded = Vec::new();
        for (key, kind, value) in replies {
            let Some(key) = wire::parse_key(&key) else {
                return Err(PyValueError::new_err(format!("not a request key: {key}")));
            };
            decoded.push((key, decode_reply(&kind, &value)?));
        }
        let document = wire::encode_replies(&decoded);
        let outcome = py.detach(|| self.run_step(document.as_bytes()))?;
        let answer = match outcome {
            Err(Ended(reason, status)) => {
                return Ok((
                    Vec::new(),
                    Vec::new(),
                    ("ended", status, Some(reason)),
                    Vec::new(),
                ));
            }
            Ok(answer) => answer,
        };
        let step = match wire::decode_step(&answer) {
            Ok(step) => step,
            Err(message) => {
                self.drop_instance();
                return Ok((
                    Vec::new(),
                    Vec::new(),
                    ("ended", 1, Some(format!("Internal({message:?})"))),
                    Vec::new(),
                ));
            }
        };
        self.memory_used.store(step.memory, Ordering::Relaxed);
        let output = step
            .output
            .iter()
            .map(|(stream, bytes)| {
                (
                    if *stream == Stream::Stdout { 1u8 } else { 2u8 },
                    PyBytes::new(py, bytes),
                )
            })
            .collect();
        let mut requests = Vec::new();
        for (key, request) in &step.requests {
            let (op, args) = encode_request(py, request)?;
            requests.push((key.to_string(), op, args));
        }
        let status = match step.status {
            WireStatus::Running => ("running", 0, None),
            WireStatus::Done(code) => ("done", code, None),
            WireStatus::Ended(reason, code) => ("ended", code, Some(reason)),
        };
        if status.0 != "running" {
            self.drop_instance();
        }
        Ok((output, requests, status, step.statuses))
    }

    /// Stop the line: a running slice ends within one epoch tick, and the next step ends the line.
    fn cancel(&self) {
        self.cancelled.store(true, Ordering::SeqCst);
    }

    /// Bytes the machine holds now, as it counts them.
    #[getter]
    fn memory_used(&self) -> u64 {
        self.memory_used.load(Ordering::Relaxed)
    }

    /// Instructions the line has executed so far.
    #[getter]
    fn fuel_used(&self) -> u64 {
        self.fuel_used.load(Ordering::Relaxed)
    }
}

impl ShellMachine {
    fn run_step(&self, document: &[u8]) -> PyResult<Result<String, Ended>> {
        // A lock a thread of the parent held at the fork is held in the child by no thread.
        if self.pid != std::process::id() {
            return Ok(Err(Ended(
                "Internal(\"the line belongs to the process that started it\")".to_owned(),
                1,
            )));
        }
        let mut guard = self
            .instance
            .try_lock()
            .map_err(|_| PyRuntimeError::new_err("a step of this line is already running"))?;
        let Some(instance) = guard.as_mut() else {
            return Ok(Err(Ended("Internal(\"the line has ended\")".to_owned(), 1)));
        };
        if self.cancelled.load(Ordering::SeqCst) {
            *guard = None;
            return Ok(Err(Ended("Cancelled".to_owned(), CANCELLED_STATUS)));
        }
        let outcome =
            on_slice_thread(|| instance.call(Export::Step, document)).and_then(|called| called);
        self.fuel_used
            .store(instance.fuel_used(), Ordering::Relaxed);
        if outcome.is_err() {
            *guard = None;
        }
        Ok(outcome)
    }

    fn drop_instance(&self) {
        if let Ok(mut guard) = self.instance.lock() {
            *guard = None;
        }
    }
}

// ---------------------------------------------------------------------------
// The runtime
// ---------------------------------------------------------------------------

#[derive(Clone)]
struct Runtime {
    engine: Engine,
    module: Module,
}

/// One process's runtime: made once in each process, never shared with a child it forks.
struct ProcessRuntime {
    pid: u32,
    /// Whether this process found another's cell: it is a forked child.
    forked: bool,
    /// The parent's runtime, when it was whole at the fork: its engine and module serve the child too.
    inherited: Option<Runtime>,
    runtime: OnceLock<Result<Runtime, String>>,
}

/// The runtime of the process that published it last. A child finds its parent's here and
/// publishes its own, never entering a cell or a lock another process's thread may have held.
static PROCESS_RUNTIME: AtomicPtr<ProcessRuntime> = AtomicPtr::new(std::ptr::null_mut());

/// The engine and the compiled module, made once a process, and the thread that advances the epoch.
fn runtime() -> Result<&'static Runtime, String> {
    let held = process_runtime();
    held.runtime
        .get_or_init(|| {
            let runtime = match &held.inherited {
                Some(runtime) => runtime.clone(),
                None => compile(held.forked)?,
            };
            start_ticking(&runtime.engine)?;
            Ok(runtime)
        })
        .as_ref()
        .map_err(Clone::clone)
}

/// This process's runtime cell, published by compare and exchange the first time this process asks.
fn process_runtime() -> &'static ProcessRuntime {
    let pid = std::process::id();
    loop {
        let seen = PROCESS_RUNTIME.load(Ordering::Acquire);
        // SAFETY: every pointer published here comes from `Box::leak` and is never freed.
        let held = unsafe { seen.as_ref() };
        if let Some(held) = held.filter(|held| held.pid == pid) {
            return held;
        }
        // A parent's runtime still being made is never waited on: its maker is not in this process.
        let inherited = held.and_then(|held| held.runtime.get()?.as_ref().ok().cloned());
        let fresh: &'static mut ProcessRuntime = Box::leak(Box::new(ProcessRuntime {
            pid,
            forked: held.is_some(),
            inherited,
            runtime: OnceLock::new(),
        }));
        let fresh: *mut ProcessRuntime = fresh;
        if PROCESS_RUNTIME
            .compare_exchange(seen, fresh, Ordering::AcqRel, Ordering::Acquire)
            .is_ok()
        {
            // SAFETY: `fresh` was leaked above and is never freed.
            return unsafe { &*fresh };
        }
        // Another thread of this process published first; its cell is used, and this one is never freed.
    }
}

/// Compile the module. A forked child compiles on one thread: the parallel pool its parent
/// started has no threads in the child.
fn compile(forked: bool) -> Result<Runtime, String> {
    let mut config = wasmtime::Config::new();
    config.consume_fuel(true);
    // Unix signals, not Mach ports, catch a trap on macOS, so a forked child can run a line.
    config.macos_use_mach_ports(false);
    config.epoch_interruption(true);
    config.async_stack_size(WASM_STACK_BYTES);
    config.max_wasm_stack(WASM_STACK_BYTES);
    config.parallel_compilation(!forked);
    let engine = Engine::new(&config).map_err(|e| format!("the runtime did not start: {e}"))?;
    let module = Module::new(&engine, MODULE)
        .map_err(|e| format!("the shell module did not compile: {e}"))?;
    Ok(Runtime { engine, module })
}

/// Start the thread that advances the epoch: once in each process, with its runtime.
fn start_ticking(engine: &Engine) -> Result<(), String> {
    let ticking = engine.clone();
    std::thread::Builder::new()
        .name("vfs-shell-epoch".to_owned())
        .spawn(move || {
            loop {
                std::thread::sleep(EPOCH_TICK);
                ticking.increment_epoch();
            }
        })
        .map_err(|e| format!("the epoch thread did not start: {e}"))?;
    Ok(())
}

/// Bytes of stack a slice's thread has: the module's own frames, and the host's beneath them.
const SLICE_THREAD_STACK_BYTES: usize = WASM_STACK_BYTES + (4 << 20);

/// Run `work` on a thread with a stack of known size, so the module's frames fit whatever the
/// calling thread's own stack is.
fn on_slice_thread<T: Send>(work: impl FnOnce() -> T + Send) -> Result<T, Ended> {
    std::thread::scope(|scope| {
        std::thread::Builder::new()
            .name("vfs-shell-slice".to_owned())
            .stack_size(SLICE_THREAD_STACK_BYTES)
            .spawn_scoped(scope, work)
            .map_err(|e| {
                Ended(
                    format!(
                        "Internal({:?})",
                        format!("the slice thread did not start: {e}")
                    ),
                    1,
                )
            })?
            .join()
            .map_err(|_| Ended("Internal(\"the slice thread panicked\")".to_owned(), 1))
    })
}

/// Why the runtime stopped a call: the reason in the machine's own words, and the status.
struct Ended(String, i32);

/// What the epoch callback stopped a call for.
#[derive(Clone, Copy)]
enum Stop {
    Cancelled,
    Deadline,
}

struct Data {
    memory_limit: usize,
    memory_refused: bool,
    /// The fuel the store held when this step began, and the slice it may spend.
    step_start: u64,
    slice: u64,
    cancelled: Arc<AtomicBool>,
    deadline: Option<Instant>,
    stopped: Option<Stop>,
}

impl ResourceLimiter for Data {
    fn memory_growing(
        &mut self,
        _current: usize,
        desired: usize,
        _maximum: Option<usize>,
    ) -> wasmtime::Result<bool> {
        if desired > self.memory_limit {
            self.memory_refused = true;
            return Err(wasmtime::format_err!("the module's memory limit"));
        }
        Ok(true)
    }

    fn table_growing(
        &mut self,
        _current: usize,
        _desired: usize,
        _maximum: Option<usize>,
    ) -> wasmtime::Result<bool> {
        Ok(true)
    }
}

#[derive(Clone, Copy)]
enum Export {
    Start,
    Step,
}

struct Instance {
    store: Store<Data>,
    memory: Memory,
    buffer: TypedFunc<u32, u32>,
    buffer_address: TypedFunc<(), u32>,
    start: TypedFunc<u32, u32>,
    step: TypedFunc<u32, u32>,
    fuel: u64,
}

impl Instance {
    fn new(
        fuel: u64,
        slice: u64,
        memory_limit: usize,
        deadline: Option<Instant>,
        cancelled: Arc<AtomicBool>,
    ) -> Result<Instance, Ended> {
        let internal = |message: String| Ended(format!("Internal({message:?})"), 1);
        let runtime = runtime().map_err(internal)?;
        let data = Data {
            memory_limit,
            memory_refused: false,
            step_start: fuel,
            slice,
            cancelled,
            deadline,
            stopped: None,
        };
        let mut store = Store::new(&runtime.engine, data);
        store.limiter(|data| data);
        store.set_fuel(fuel).map_err(|e| internal(e.to_string()))?;
        store.set_epoch_deadline(1);
        store.epoch_deadline_callback(|mut state| {
            let data = state.data_mut();
            if data.cancelled.load(Ordering::SeqCst) {
                data.stopped = Some(Stop::Cancelled);
                return Ok(UpdateDeadline::Interrupt);
            }
            if data.deadline.is_some_and(|at| Instant::now() >= at) {
                data.stopped = Some(Stop::Deadline);
                return Ok(UpdateDeadline::Interrupt);
            }
            Ok(UpdateDeadline::Continue(1))
        });
        let mut linker = Linker::new(&runtime.engine);
        linker
            .func_wrap("host", "slice_spent", |caller: Caller<'_, Data>| -> i32 {
                let left = caller.get_fuel().unwrap_or(0);
                let data = caller.data();
                i32::from(data.step_start.saturating_sub(left) >= data.slice)
            })
            .map_err(|e| internal(e.to_string()))?;
        // Instantiating runs the module's own start-up, which spends fuel like any other call.
        let instance = linker
            .instantiate(&mut store, &runtime.module)
            .map_err(|e| match e.downcast_ref::<Trap>() {
                Some(Trap::OutOfFuel) => Ended(format!("Budget(\"fuel\", {fuel})"), BUDGET_STATUS),
                _ => internal(e.to_string()),
            })?;
        let memory = instance
            .get_memory(&mut store, "memory")
            .ok_or_else(|| internal("the module exports no memory".to_owned()))?;
        let typed = |store: &mut Store<Data>, name: &str| {
            instance
                .get_typed_func::<u32, u32>(store, name)
                .map_err(|e| internal(e.to_string()))
        };
        let buffer = typed(&mut store, "buffer")?;
        let start = typed(&mut store, "start")?;
        let step = typed(&mut store, "step")?;
        let buffer_address = instance
            .get_typed_func::<(), u32>(&mut store, "buffer_address")
            .map_err(|e| internal(e.to_string()))?;
        Ok(Instance {
            store,
            memory,
            buffer,
            buffer_address,
            start,
            step,
            fuel,
        })
    }

    fn fuel_used(&self) -> u64 {
        self.fuel.saturating_sub(self.store.get_fuel().unwrap_or(0))
    }

    /// Put `document` in the module's buffer, call the export, and read back what it left.
    fn call(&mut self, export: Export, document: &[u8]) -> Result<String, Ended> {
        self.store.data_mut().step_start = self.store.get_fuel().unwrap_or(0);
        let len = u32::try_from(document.len())
            .map_err(|_| Ended("Budget(\"memory\", 4294967295)".to_owned(), BUDGET_STATUS))?;
        let at = self
            .buffer
            .call(&mut self.store, len)
            .map_err(|e| self.ended(&e))?;
        self.memory
            .write(&mut self.store, at as usize, document)
            .map_err(|e| Ended(format!("Internal({:?})", e.to_string()), 1))?;
        let func = match export {
            Export::Start => &self.start,
            Export::Step => &self.step,
        };
        let out_len = func
            .call(&mut self.store, len)
            .map_err(|e| self.ended(&e))?;
        let at = self
            .buffer_address
            .call(&mut self.store, ())
            .map_err(|e| self.ended(&e))?;
        let mut bytes = vec![0u8; out_len as usize];
        self.memory
            .read(&self.store, at as usize, &mut bytes)
            .map_err(|e| Ended(format!("Internal({:?})", e.to_string()), 1))?;
        String::from_utf8(bytes).map_err(|_| {
            Ended(
                "Internal(\"the module answered with text that is not UTF-8\")".to_owned(),
                1,
            )
        })
    }

    /// Name why the runtime stopped a call, in the words the machine uses for its own ends.
    fn ended(&self, error: &wasmtime::Error) -> Ended {
        let data = self.store.data();
        if let Some(stop) = data.stopped {
            return match stop {
                Stop::Cancelled => Ended("Cancelled".to_owned(), CANCELLED_STATUS),
                Stop::Deadline => Ended("Deadline".to_owned(), DEADLINE_STATUS),
            };
        }
        if data.memory_refused {
            return Ended(
                format!("Budget(\"module_memory\", {})", data.memory_limit),
                BUDGET_STATUS,
            );
        }
        match error.downcast_ref::<Trap>() {
            Some(Trap::OutOfFuel) => {
                Ended(format!("Budget(\"fuel\", {})", self.fuel), BUDGET_STATUS)
            }
            Some(Trap::StackOverflow) => Ended("Budget(\"stack\", 0)".to_owned(), BUDGET_STATUS),
            Some(trap) => Ended(
                format!("Internal({:?})", format!("the machine trapped: {trap}")),
                1,
            ),
            None => Ended(format!("Internal({:?})", error.to_string()), 1),
        }
    }
}

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

fn limits_from(given: Option<&std::collections::HashMap<String, u64>>) -> Limits {
    let mut limits = Limits::default();
    let Some(given) = given else {
        return limits;
    };
    let get = |key: &str| given.get(key).copied();
    let size = |v: u64| usize::try_from(v).unwrap_or(usize::MAX);
    let count = |v: u64| u32::try_from(v).unwrap_or(u32::MAX);
    if let Some(v) = get("memory_bytes") {
        limits.memory_bytes = size(v);
    }
    if let Some(v) = get("loop_iterations") {
        limits.loop_iterations = v;
    }
    if let Some(v) = get("function_depth") {
        limits.function_depth = count(v);
    }
    if let Some(v) = get("nesting") {
        limits.nesting = count(v);
    }
    if let Some(v) = get("slice") {
        limits.slice = v;
    }
    if let Some(v) = get("output_bytes") {
        limits.output_bytes = v;
    }
    if let Some(v) = get("verb_calls") {
        limits.verb_calls = v;
    }
    if let Some(v) = get("source_bytes") {
        limits.parse.source_bytes = size(v);
    }
    if let Some(v) = get("tokens") {
        limits.parse.tokens = count(v);
    }
    if let Some(v) = get("depth") {
        limits.parse.depth = count(v);
    }
    if let Some(v) = get("pipeline_stages") {
        limits.parse.pipeline_stages = count(v);
    }
    limits
}

fn kind_of(name: &str) -> EntryKind {
    if name == "directory" {
        EntryKind::Directory
    } else {
        EntryKind::File
    }
}

fn error_of(name: &str) -> HostError {
    match name {
        "not_found" => HostError::NotFound,
        "not_a_directory" => HostError::NotADirectory,
        "is_a_directory" => HostError::IsADirectory,
        "exists" => HostError::Exists,
        "not_empty" => HostError::NotEmpty,
        "permission_denied" => HostError::PermissionDenied,
        "unsupported" => HostError::Unsupported,
        "io" => HostError::Io,
        "busy" => HostError::Busy,
        _ => HostError::Invalid,
    }
}

fn decode_reply(kind: &str, value: &Bound<'_, PyAny>) -> PyResult<Reply> {
    Ok(match kind {
        "data" => {
            let (bytes, eof): (Vec<u8>, bool) = value.extract()?;
            Reply::Data { bytes, eof }
        }
        "done" => Reply::Done,
        "stat" => {
            // Four fields lack the rights (neither is held), three the time too (not kept), and
            // two the bit too (a host that keeps none).
            type Facts = (String, u64, bool, Option<i64>, bool, bool);
            let (kind, size, executable, modified, readable, writable): Facts = value
                .extract()
                .or_else(|_| {
                    value.extract().map(|(kind, size, executable, modified)| {
                        (kind, size, executable, modified, false, false)
                    })
                })
                .or_else(|_| {
                    value.extract().map(|(kind, size, executable)| {
                        (kind, size, executable, None, false, false)
                    })
                })
                .or_else(|_| {
                    value
                        .extract()
                        .map(|(kind, size)| (kind, size, false, None, false, false))
                })?;
            Reply::Stat {
                kind: kind_of(&kind),
                size,
                executable,
                readable,
                writable,
                modified,
            }
        }
        "entries" => {
            // A page is `(entries, next)`; a bare list of entries is the whole listing.
            let (value, next) = match value.extract::<(Bound<'_, PyAny>, Option<String>)>() {
                Ok((entries, next)) => (entries, next),
                Err(_) => (value.clone(), None),
            };
            let mut entries = Vec::new();
            for item in value.try_iter()? {
                let item = item?;
                type Listed = (String, String, bool, bool, bool);
                let (name, kind, executable, readable, writable): Listed = item
                    .extract()
                    .or_else(|_| {
                        item.extract()
                            .map(|(name, kind, executable)| (name, kind, executable, false, false))
                    })
                    .or_else(|_| {
                        item.extract()
                            .map(|(name, kind)| (name, kind, false, false, false))
                    })?;
                entries.push(Entry {
                    name,
                    kind: kind_of(&kind),
                    executable,
                    readable,
                    writable,
                });
            }
            Reply::Entries { entries, next }
        }
        "text" => Reply::Text(value.extract()?),
        "error" => Reply::Error(error_of(&value.extract::<String>()?)),
        "library" => Reply::Library,
        "started" => Reply::Started {
            input: value.extract::<Option<bool>>()?.unwrap_or(false),
        },
        "output" => {
            let (stdout, stderr, status): (Vec<u8>, Vec<u8>, Option<i32>) = value.extract()?;
            Reply::Output {
                stdout,
                stderr,
                status,
            }
        }
        "refused" => {
            let (status, message): (i32, String) = value.extract()?;
            Reply::Refused { status, message }
        }
        other => return Err(PyValueError::new_err(format!("not a reply kind: {other}"))),
    })
}

fn encode_request<'py>(
    py: Python<'py>,
    request: &Request,
) -> PyResult<(&'static str, Bound<'py, PyDict>)> {
    let args = PyDict::new(py);
    let op = match request {
        Request::Read {
            path,
            open,
            offset,
            length,
        } => {
            args.set_item("path", path)?;
            args.set_item("open", open.to_string())?;
            args.set_item("offset", offset)?;
            args.set_item("length", length)?;
            "read"
        }
        Request::Write { path, data, mode } => {
            args.set_item("path", path)?;
            args.set_item("data", PyBytes::new(py, data))?;
            args.set_item(
                "mode",
                match mode {
                    WriteMode::Truncate => "truncate",
                    WriteMode::Append => "append",
                    WriteMode::CreateNew => "create_new",
                },
            )?;
            "write"
        }
        Request::Touch { path } => {
            args.set_item("path", path)?;
            "touch"
        }
        Request::Stat { path } => {
            args.set_item("path", path)?;
            "stat"
        }
        Request::List { path, after } => {
            args.set_item("path", path)?;
            args.set_item("after", after)?;
            "list"
        }
        Request::Mkdir { path, parents } => {
            args.set_item("path", path)?;
            args.set_item("parents", parents)?;
            "mkdir"
        }
        Request::Remove { path, recursive } => {
            args.set_item("path", path)?;
            args.set_item("recursive", recursive)?;
            "remove"
        }
        Request::Copy {
            from,
            to,
            recursive,
            replace,
        } => {
            args.set_item("source", from)?;
            args.set_item("target", to)?;
            args.set_item("recursive", recursive)?;
            args.set_item("replace", replace)?;
            "copy"
        }
        Request::Move { from, to, replace } => {
            args.set_item("source", from)?;
            args.set_item("target", to)?;
            args.set_item("replace", replace)?;
            "move"
        }
        Request::Chmod { path, executable } => {
            args.set_item("path", path)?;
            args.set_item("executable", executable)?;
            "chmod"
        }
        Request::Value { name } => {
            args.set_item("name", name)?;
            "value"
        }
        Request::Wait { millis } => {
            args.set_item("millis", millis)?;
            "wait"
        }
        Request::Start {
            name,
            args: words,
            cwd,
            piped,
        } => {
            args.set_item("name", name)?;
            args.set_item("args", words)?;
            args.set_item("cwd", cwd)?;
            args.set_item("piped", piped)?;
            "start"
        }
        Request::Feed { program, data, eof } => {
            args.set_item("program", program.to_string())?;
            args.set_item("data", PyBytes::new(py, data))?;
            args.set_item("eof", eof)?;
            "feed"
        }
    };
    Ok((op, args))
}
