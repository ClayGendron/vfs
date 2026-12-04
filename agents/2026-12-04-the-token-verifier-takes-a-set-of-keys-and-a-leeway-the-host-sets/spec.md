# The token verifier takes a set of keys, and a leeway the host sets

A draft, written on 2026-12-04 from the landing of [a verified token becomes an authority at the edge and nowhere else](../2026-11-25-a-verified-token-becomes-an-authority-at-the-edge-and-nowhere-else/spec.md). The facts were read on `dev` at `cfd698dc` with that change applied. It is not reviewed, and nothing is built. It serves no roadmap story.

## The outcome wanted

A host can rotate its issuer's signing key without refusing every caller for the length of the rotation, and can admit the clock skew its own fleet has.

## Builds on

- [A verified token becomes an authority at the edge and nowhere else](../2026-11-25-a-verified-token-becomes-an-authority-at-the-edge-and-nowhere-else/spec.md). Its decision 7 takes one RSA public key; its choice 5 says "a trusted key set or a second algorithm can be added without broadening existing configurations"; and zero leeway is pinned by `test_dates_are_checked_with_no_leeway`.

## What the code does today

- `PyJWTVerifier(*, issuer, audience, public_key)` holds one RSA key (`src/vfs/mcp/auth.py:93-106`).
- It decodes with `algorithms=[ALGORITHM]` and `leeway=0`, a literal (`auth.py:116-119`).
- `TokenVerifier` is a protocol of one method, so a host can pass a verifier of its own.

## The problem

Both are true by decision, and both have a cost the spec did not price.

1. **One key.** An issuer that rotates its key signs with the new key from one moment on. A host holding the old key refuses every token after that moment until it is restarted with the new one; a host given the new key early refuses every token still signed with the old. There is no configuration under which both verify.
2. **Zero leeway.** A token whose `nbf` or `iat` is one second ahead of the host's clock is refused. Identity providers issue tokens stamped with their own clock, and a skew of a second or two between two machines is ordinary. The refusal is indistinguishable from a bad token, by the spec's own design, so the operator sees refusals and no cause.

Not run: no rotation and no skewed token was tried for this spec. A host can work around both today by writing its own `TokenVerifier`.

## Decisions to make

1. **A set of keys.** `public_keys: Sequence[bytes]`, tried in turn, or keyed by the token's `kid`. Trying in turn needs no header trust; `kid` lookup reads an unverified header to choose a key.
2. **Key discovery.** Whether a JWKS endpoint is ever fetched. The earlier spec says discovery "has no configuration or refresh budget on dev"; a fetch is a network call on the verification path.
3. **Leeway.** A constructor argument with a default of zero and a small ceiling, so the pinned behaviour stays the default; or no argument, and the cost is written down as accepted.
4. **Whether the answer is "write a verifier of your own"** and the shipped one stays minimal, with a documented example of a rotating verifier.

## Tests

Not decided. A two-key verifier admits a token signed by either key and refuses one signed by a third; the zero-leeway test stays as the default's pin; a leeway test spies on the decoder and reads no clock, as the existing one does.

## Scope

In: the shipped verifier's constructor. Out: the protocol, the mapping from a verified token to an authority, and every algorithm but RS256.

## Not checked

- What the MCP SDK's own middleware offers for key sets.
- The leeway the common identity providers recommend.

## One line

The shipped token verifier holds one key and allows no clock skew, so a key rotation or a one-second skew refuses every caller until it can take more than one key and a small leeway.
