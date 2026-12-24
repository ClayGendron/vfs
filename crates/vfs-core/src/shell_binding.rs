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
    BUDGET_STATUS as SHELL_BUDGET_STATUS, BudgetKey, CANCELLED_STATUS as SHELL_CANCELLED_STATUS,
    Config, ENV_BYTES as SHELL_ENV_BYTES, Entry, EntryKind, Fatal, HOST_SET as SHELL_HOST_SET,
    HostError, Limits, LookupEntry, ProgramKind, Reply, Request, Stream, WriteMode,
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

/// The status a line exits with when its deadline, budget, or cancel ends it.
pub const DEADLINE_STATUS: i32 = 124;
pub const BUDGET_STATUS: i32 = SHELL_BUDGET_STATUS;
pub const CANCELLED_STATUS: i32 = SHELL_CANCELLED_STATUS;

/// Bytes of exported names and values a line's end reports; over it, the count alone.
pub const ENV_BYTES: usize = SHELL_ENV_BYTES;
/// The variables a host sets for every line, which a line's end never reports.
pub const HOST_SET: &[&str] = &SHELL_HOST_SET;

/// Request op names that do not count against `verb_calls` (matches `Request::is_counted`).
pub const UNCOUNTED_OPS: &[&str] = &["value", "wait", "feed", "drop"];

/// Every budget a line runs under by name, at its default: the machine's, the module's and its fuel.
pub fn default_budgets() -> Vec<(&'static str, u64)> {
    let limits = Limits::default();
    let size = |v: usize| u64::try_from(v).unwrap_or(u64::MAX);
    vec![
        (BudgetKey::MemoryBytes.as_str(), size(limits.memory_bytes)),
        (BudgetKey::LoopIterations.as_str(), limits.loop_iterations),
        (
            BudgetKey::FunctionDepth.as_str(),
            u64::from(limits.function_depth),
        ),
        (BudgetKey::Nesting.as_str(), u64::from(limits.nesting)),
        (BudgetKey::Slice.as_str(), limits.slice),
        (BudgetKey::OutputBytes.as_str(), limits.output_bytes),
        (BudgetKey::VerbCalls.as_str(), limits.verb_calls),
        (
            BudgetKey::SourceBytes.as_str(),
            size(limits.parse.source_bytes),
        ),
        (BudgetKey::Tokens.as_str(), u64::from(limits.parse.tokens)),
        (BudgetKey::Depth.as_str(), u64::from(limits.parse.depth)),
        (
            BudgetKey::PipelineStages.as_str(),
            u64::from(limits.parse.pipeline_stages),
        ),
        ("fuel_slice", FUEL_SLICE),
        ("module_memory_bytes", size(MODULE_MEMORY_BYTES)),
        ("fuel", FUEL),
    ]
}

/// A line's end as Python reads it: the directory, the bytes counted, and the variables kept.
type EndTuple = (String, u64, Option<Vec<(String, String)>>);

type StepTuple<'py> = (
    Vec<(u8, Bound<'py, PyBytes>)>,
    Vec<(String, &'static str, Bound<'py, PyDict>)>,
    (&'static str, i32, Option<Bound<'py, PyDict>>),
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
    terminal_span: Mutex<Option<(String, u64, u64)>>,
    end_state: Mutex<Option<EndTuple>>,
}

#[pymethods]
impl ShellMachine {
    /// Parse `source` and make a machine ready to run it. A line that does not
    /// parse raises `ValueError(kind, message, fields)`, `fields` a dict of what its kind
    /// carries (its place, what was expected, a refused construct, or budget key and limit);
    /// `fuel` is the line's instructions and `deadline` the seconds it may run in all;
    /// `host_programs` are the program names the host resolves at each start, as `programs`
    /// are the library's.
    #[new]
    #[pyo3(signature = (source, *, env, cwd, name, args, stdin, programs, pid, host_programs=Vec::new(), limits=None, fuel=None, deadline=None, brand=None, host_manuals=Vec::new(), host_spellings=Vec::new(), default_path=None, refused_programs=Vec::new(), refused_builtins=Vec::new()))]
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
        brand: Option<String>,
        host_manuals: Vec<(String, String)>,
        host_spellings: Vec<(String, String)>,
        default_path: Option<String>,
        refused_programs: Vec<String>,
        refused_builtins: Vec<String>,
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
            brand: brand.unwrap_or_else(|| shell::manuals::DEFAULT_BRAND.to_owned()),
            host_manuals,
            host_spellings,
            default_path: default_path.unwrap_or_else(|| Config::default().default_path),
            refused_programs,
            refused_builtins,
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
            return Err(Ended::Timeout.to_start_err(py));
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
            .map_err(|ended| ended.to_start_err(py))?;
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
            terminal_span: Mutex::new(None),
            end_state: Mutex::new(None),
        })
    }

    /// Give the replies to what the last step asked, and run on. Returns the
    /// output, the requests, the status: `("running", 0, None)`,
    /// `("done", status, None)` or `("ended", status, ended_dict)`, and the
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
            Err(ended) => {
                self.set_terminal_span(None);
                return Ok((
                    Vec::new(),
                    Vec::new(),
                    ("ended", ended.status(), Some(ended.to_py(py)?)),
                    Vec::new(),
                ));
            }
            Ok(answer) => answer,
        };
        let step = match wire::decode_step(&answer) {
            Ok(step) => step,
            Err(message) => {
                self.drop_instance();
                self.set_terminal_span(None);
                let ended = Ended::Internal(message);
                return Ok((
                    Vec::new(),
                    Vec::new(),
                    ("ended", ended.status(), Some(ended.to_py(py)?)),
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
            WireStatus::Done(code) => {
                self.set_terminal_span(
                    step.terminal
                        .map(|span| (span.open.to_string(), span.start, span.end)),
                );
                self.set_end_state(step.end.map(|end| (end.cwd, end.bytes, end.exported)));
                ("done", code, None)
            }
            WireStatus::Ended(fatal, code) => {
                self.set_terminal_span(None);
                ("ended", code, Some(Ended::from_fatal(fatal).to_py(py)?))
            }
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

    /// The `(open_key, start, end)` stdout span of a completed terminal plain `cat`, if any.
    #[getter]
    fn terminal_span(&self) -> Option<(String, u64, u64)> {
        self.terminal_span
            .lock()
            .ok()
            .and_then(|guard| guard.clone())
    }

    /// Where a line that ran to its end left its shell: `(cwd, bytes, exported)`, with
    /// `exported` `None` when the bytes are over `SHELL_ENV_BYTES`. `None` for any other line.
    #[getter]
    fn end_state(&self) -> Option<EndTuple> {
        self.end_state.lock().ok().and_then(|guard| guard.clone())
    }
}

impl ShellMachine {
    fn run_step(&self, document: &[u8]) -> PyResult<Result<String, Ended>> {
        // A lock a thread of the parent held at the fork is held in the child by no thread.
        if self.pid != std::process::id() {
            return Ok(Err(Ended::Internal(
                "the line belongs to the process that started it".to_owned(),
            )));
        }
        let mut guard = self
            .instance
            .try_lock()
            .map_err(|_| PyRuntimeError::new_err("a step of this line is already running"))?;
        let Some(instance) = guard.as_mut() else {
            return Ok(Err(Ended::Internal("the line has ended".to_owned())));
        };
        if self.cancelled.load(Ordering::SeqCst) {
            *guard = None;
            return Ok(Err(Ended::Cancelled));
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

    fn set_terminal_span(&self, span: Option<(String, u64, u64)>) {
        if let Ok(mut guard) = self.terminal_span.lock() {
            *guard = span;
        }
    }

    fn set_end_state(&self, end: Option<EndTuple>) {
        if let Ok(mut guard) = self.end_state.lock() {
            *guard = end;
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
    // Compiled code checks its own bounds and takes no fault handler of the process, so another
    // WebAssembly engine beside this one keeps its own, whichever started first.
    config.signals_based_traps(false);
    // Read only where a handler is taken, which the line above turns off; kept so that a forked
    // child could still run a line.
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
            .map_err(|e| Ended::Internal(format!("the slice thread did not start: {e}")))?
            .join()
            .map_err(|_| Ended::Internal("the slice thread panicked".to_owned()))
    })
}

/// Why the machine or runtime stopped a call, in structured form.
enum Ended {
    Budget { budget: &'static str, limit: u64 },
    Cancelled,
    Timeout,
    Internal(String),
}

impl Ended {
    fn from_fatal(fatal: Fatal) -> Ended {
        match fatal {
            Fatal::Budget(budget, limit) => Ended::Budget {
                budget: budget.as_str(),
                limit,
            },
            Fatal::Cancelled => Ended::Cancelled,
            Fatal::Internal(message) => Ended::Internal(message),
        }
    }

    const fn status(&self) -> i32 {
        match self {
            Ended::Budget { .. } => BUDGET_STATUS,
            Ended::Cancelled => CANCELLED_STATUS,
            Ended::Timeout => DEADLINE_STATUS,
            Ended::Internal(_) => 1,
        }
    }

    fn to_py<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        let dict = PyDict::new(py);
        match self {
            Ended::Budget { budget, limit } => {
                dict.set_item("kind", "budget")?;
                dict.set_item("budget", *budget)?;
                dict.set_item("limit", *limit)?;
            }
            Ended::Cancelled => {
                dict.set_item("kind", "cancelled")?;
            }
            Ended::Timeout => {
                dict.set_item("kind", "timeout")?;
            }
            Ended::Internal(message) => {
                dict.set_item("kind", "internal")?;
                dict.set_item("message", message)?;
            }
        }
        Ok(dict)
    }

    fn to_start_err(&self, py: Python<'_>) -> PyErr {
        let fields = PyDict::new(py);
        let (kind, message) = match self {
            Ended::Budget { budget, limit } => {
                let _ = fields.set_item("budget", *budget);
                let _ = fields.set_item("limit", *limit);
                ("budget", format!("{budget} budget of {limit} exceeded"))
            }
            Ended::Timeout => ("timeout", "the line's deadline passed".to_owned()),
            Ended::Cancelled => ("cancelled", "cancelled".to_owned()),
            Ended::Internal(message) => ("internal", message.clone()),
        };
        PyValueError::new_err((kind, message, fields.unbind()))
    }
}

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
        let runtime = runtime().map_err(Ended::Internal)?;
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
        store
            .set_fuel(fuel)
            .map_err(|e| Ended::Internal(e.to_string()))?;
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
            .map_err(|e| Ended::Internal(e.to_string()))?;
        // Instantiating runs the module's own start-up, which spends fuel like any other call.
        let instance = linker
            .instantiate(&mut store, &runtime.module)
            .map_err(|e| match e.downcast_ref::<Trap>() {
                Some(Trap::OutOfFuel) => Ended::Budget {
                    budget: "fuel",
                    limit: fuel,
                },
                _ => Ended::Internal(e.to_string()),
            })?;
        let memory = instance
            .get_memory(&mut store, "memory")
            .ok_or_else(|| Ended::Internal("the module exports no memory".to_owned()))?;
        let typed = |store: &mut Store<Data>, name: &str| {
            instance
                .get_typed_func::<u32, u32>(store, name)
                .map_err(|e| Ended::Internal(e.to_string()))
        };
        let buffer = typed(&mut store, "buffer")?;
        let start = typed(&mut store, "start")?;
        let step = typed(&mut store, "step")?;
        let buffer_address = instance
            .get_typed_func::<(), u32>(&mut store, "buffer_address")
            .map_err(|e| Ended::Internal(e.to_string()))?;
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
        let len = u32::try_from(document.len()).map_err(|_| Ended::Budget {
            budget: BudgetKey::MemoryBytes.as_str(),
            limit: u64::from(u32::MAX),
        })?;
        let at = self
            .buffer
            .call(&mut self.store, len)
            .map_err(|e| self.ended(&e))?;
        self.memory
            .write(&mut self.store, at as usize, document)
            .map_err(|e| Ended::Internal(e.to_string()))?;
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
            .map_err(|e| Ended::Internal(e.to_string()))?;
        String::from_utf8(bytes).map_err(|_| {
            Ended::Internal("the module answered with text that is not UTF-8".to_owned())
        })
    }

    /// Name why the runtime stopped a call, as a structured `Ended`.
    fn ended(&self, error: &wasmtime::Error) -> Ended {
        let data = self.store.data();
        if let Some(stop) = data.stopped {
            return match stop {
                Stop::Cancelled => Ended::Cancelled,
                Stop::Deadline => Ended::Timeout,
            };
        }
        if data.memory_refused {
            return Ended::Budget {
                budget: "module_memory_bytes",
                limit: u64::try_from(data.memory_limit).unwrap_or(u64::MAX),
            };
        }
        match error.downcast_ref::<Trap>() {
            Some(Trap::OutOfFuel) => Ended::Budget {
                budget: "fuel",
                limit: self.fuel,
            },
            Some(Trap::StackOverflow) => Ended::Budget {
                budget: "stack",
                limit: 0,
            },
            Some(trap) => Ended::Internal(format!("the machine trapped: {trap}")),
            None => Ended::Internal(error.to_string()),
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
    let get = |key: BudgetKey| given.get(key.as_str()).copied();
    let size = |v: u64| usize::try_from(v).unwrap_or(usize::MAX);
    let count = |v: u64| u32::try_from(v).unwrap_or(u32::MAX);
    if let Some(v) = get(BudgetKey::MemoryBytes) {
        limits.memory_bytes = size(v);
    }
    if let Some(v) = get(BudgetKey::LoopIterations) {
        limits.loop_iterations = v;
    }
    if let Some(v) = get(BudgetKey::FunctionDepth) {
        limits.function_depth = count(v);
    }
    if let Some(v) = get(BudgetKey::Nesting) {
        limits.nesting = count(v);
    }
    if let Some(v) = get(BudgetKey::Slice) {
        limits.slice = v;
    }
    if let Some(v) = get(BudgetKey::OutputBytes) {
        limits.output_bytes = v;
    }
    if let Some(v) = get(BudgetKey::VerbCalls) {
        limits.verb_calls = v;
    }
    if let Some(v) = get(BudgetKey::SourceBytes) {
        limits.parse.source_bytes = size(v);
    }
    if let Some(v) = get(BudgetKey::Tokens) {
        limits.parse.tokens = count(v);
    }
    if let Some(v) = get(BudgetKey::Depth) {
        limits.parse.depth = count(v);
    }
    if let Some(v) = get(BudgetKey::PipelineStages) {
        limits.parse.pipeline_stages = count(v);
    }
    limits
}

fn decode_entry_kind(name: &str) -> PyResult<EntryKind> {
    EntryKind::from_wire(name)
        .ok_or_else(|| PyValueError::new_err(format!("not an entry kind: {name}")))
}

fn decode_host_error(name: &str) -> PyResult<HostError> {
    HostError::from_wire(name)
        .ok_or_else(|| PyValueError::new_err(format!("not a host error: {name}")))
}

fn decode_reply(kind: &str, value: &Bound<'_, PyAny>) -> PyResult<Reply> {
    Ok(match kind {
        "data" => {
            let (bytes, eof): (Vec<u8>, bool) = value.extract()?;
            Reply::Data { bytes, eof }
        }
        "done" => Reply::Done,
        "stat" => {
            type Facts = (String, u64, bool, Option<i64>, bool, bool);
            let (kind, size, executable, modified, readable, writable): Facts = value.extract()?;
            Reply::Stat {
                kind: decode_entry_kind(&kind)?,
                size,
                executable,
                readable,
                writable,
                modified,
            }
        }
        "entries" => {
            let (items, next): (Bound<'_, PyAny>, Option<String>) = value.extract()?;
            let mut entries = Vec::new();
            for item in items.try_iter()? {
                let item = item?;
                type Listed = (String, String, bool, bool, bool);
                let (name, kind, executable, readable, writable): Listed = item.extract()?;
                entries.push(Entry {
                    name,
                    kind: decode_entry_kind(&kind)?,
                    executable,
                    readable,
                    writable,
                });
            }
            Reply::Entries { entries, next }
        }
        "text" => Reply::Text(value.extract()?),
        "error" => Reply::Error(decode_host_error(&value.extract::<String>()?)?),
        "library" => Reply::Library,
        "started" => Reply::Started {
            input: value.extract()?,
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
        "timed_out" => Reply::TimedOut,
        "found" => {
            let mut entries = Vec::new();
            for item in value.try_iter()? {
                let item = item?;
                type FoundItem = (usize, String, bool, bool);
                let (index, kind, executable, readable): FoundItem = item.extract()?;
                entries.push(LookupEntry {
                    index,
                    kind: decode_entry_kind(&kind)?,
                    executable,
                    readable,
                });
            }
            Reply::Found { entries }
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
            terminal,
        } => {
            args.set_item("path", path)?;
            args.set_item("open", open.to_string())?;
            args.set_item("offset", offset)?;
            args.set_item("length", length)?;
            args.set_item("terminal", terminal)?;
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
            args.set_item("from", from)?;
            args.set_item("to", to)?;
            args.set_item("recursive", recursive)?;
            args.set_item("replace", replace)?;
            "copy"
        }
        Request::Move { from, to, replace } => {
            args.set_item("from", from)?;
            args.set_item("to", to)?;
            args.set_item("replace", replace)?;
            "move"
        }
        Request::Chmod { path, executable } => {
            args.set_item("path", path)?;
            args.set_item("executable", executable)?;
            "chmod"
        }
        Request::Value { kind } => {
            args.set_item("name", kind.as_wire())?;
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
        Request::Drop { program } => {
            args.set_item("program", program.to_string())?;
            "drop"
        }
        Request::Lookup {
            candidates,
            command,
        } => {
            args.set_item("candidates", candidates)?;
            args.set_item("command", command)?;
            "lookup"
        }
        Request::Execute {
            path,
            args: words,
            cwd,
            piped,
            env,
            interpreter,
            arg0,
            timeout_ms,
        } => {
            args.set_item("path", path)?;
            args.set_item("args", words)?;
            args.set_item("cwd", cwd)?;
            args.set_item("piped", piped)?;
            args.set_item("env", env)?;
            args.set_item("interpreter", interpreter)?;
            args.set_item("arg0", arg0)?;
            args.set_item("timeout_ms", timeout_ms)?;
            "execute"
        }
    };
    Ok((op, args))
}

#[cfg(test)]
mod tests {
    use super::*;
    use shell::machine::{RequestKey, ValueKind};

    #[test]
    fn uncounted_ops_matches_request_is_counted() {
        let key = RequestKey {
            task: vec![0],
            ordinal: 0,
        };
        let samples: [(&str, Request); 17] = [
            (
                "read",
                Request::Read {
                    path: "/a".to_owned(),
                    open: key.clone(),
                    offset: 0,
                    length: 1,
                    terminal: false,
                },
            ),
            (
                "write",
                Request::Write {
                    path: "/a".to_owned(),
                    data: Vec::new(),
                    mode: WriteMode::Truncate,
                },
            ),
            (
                "touch",
                Request::Touch {
                    path: "/a".to_owned(),
                },
            ),
            (
                "stat",
                Request::Stat {
                    path: "/a".to_owned(),
                },
            ),
            (
                "list",
                Request::List {
                    path: "/".to_owned(),
                    after: None,
                },
            ),
            (
                "mkdir",
                Request::Mkdir {
                    path: "/a".to_owned(),
                    parents: false,
                },
            ),
            (
                "remove",
                Request::Remove {
                    path: "/a".to_owned(),
                    recursive: false,
                },
            ),
            (
                "copy",
                Request::Copy {
                    from: "/a".to_owned(),
                    to: "/b".to_owned(),
                    recursive: false,
                    replace: false,
                },
            ),
            (
                "move",
                Request::Move {
                    from: "/a".to_owned(),
                    to: "/b".to_owned(),
                    replace: false,
                },
            ),
            (
                "chmod",
                Request::Chmod {
                    path: "/a".to_owned(),
                    executable: true,
                },
            ),
            (
                "value",
                Request::Value {
                    kind: ValueKind::Time,
                },
            ),
            ("wait", Request::Wait { millis: 1 }),
            (
                "start",
                Request::Start {
                    name: "x".to_owned(),
                    args: Vec::new(),
                    cwd: "/".to_owned(),
                    piped: false,
                },
            ),
            (
                "feed",
                Request::Feed {
                    program: key.clone(),
                    data: Vec::new(),
                    eof: true,
                },
            ),
            ("drop", Request::Drop { program: key }),
            (
                "lookup",
                Request::Lookup {
                    candidates: vec!["/bin/x".to_owned()],
                    command: Some("x".to_owned()),
                },
            ),
            (
                "execute",
                Request::Execute {
                    path: "/bin/x".to_owned(),
                    args: Vec::new(),
                    cwd: "/".to_owned(),
                    piped: false,
                    env: Vec::new(),
                    interpreter: false,
                    arg0: None,
                    timeout_ms: None,
                },
            ),
        ];
        for (op, req) in &samples {
            assert_eq!(
                !req.is_counted(),
                UNCOUNTED_OPS.contains(op),
                "op {op} countability mismatch"
            );
        }
    }
}
