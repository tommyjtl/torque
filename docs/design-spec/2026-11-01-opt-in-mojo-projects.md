# Opt-in Mojo projects in Torque

**Date:** 2026-11-01, America/Los_Angeles

**Status:** Future work. Official skills and platform requirements reviewed;
board inspection was read-only. No Mojo skills, compiler, environment manager or
OS packages were installed, and no Mojo program was built or run. This spec
does not authorize installation, deployment or execution.

## Goal

Let users explicitly request Mojo implementations of Linux apps, games or
computation experiments on the UNO Q. Preserve Python as the normal app/game
default. Start with a compatibility experiment before adding a supported runtime
path or promising performance benefits.

Mojo here targets the Qualcomm/Linux processor. It does not replace the resident
STM32 controller, its Arduino/Zephyr sketch, or Torque's existing Python Board API.
An explicit language request must not trigger firmware changes, new Arduino apps,
service changes or broad dependency installation.

## Skill selection

Use a reviewed subset of Modular's official [skills repository](https://github.com/modular/skills):

| Upstream skill | Proposed use |
|---|---|
| [mojo-syntax](https://github.com/modular/skills/tree/main/mojo-syntax) | Current syntax/conventions and code review guidance for every Mojo implementation |
| [mojo-python-interop](https://github.com/modular/skills/tree/main/mojo-python-interop) | Only when a requested Mojo project calls Python libraries or exposes Mojo functionality to Python |
| [new-modular-project](https://github.com/modular/skills/tree/main/new-modular-project) | Reference for adapting project setup, not an automatic provisioning workflow on this board |

The general setup skill includes compiler-tool installation and MAX environment
provisioning. Those assumptions are unsuitable as routine prerequisites in Torque.
GPU-kernel, model import/serving/profiling and other MAX skills are outside this
first app/game experiment and should not be bulk-installed.

Propose one Torque-facing **`uno-q-mojo`** router skill. Vendor the selected
upstream content and required references beneath it, preserving licenses/notices
and recording the source revision. Keep optional interop detail out of the initial
context until relevant. Do not advertise each upstream skill independently with
broad triggers that could change ordinary game behavior.

Pin the reviewed skill revision together with a tested compiler version/channel.
The syntax skill tracks evolving Mojo; latest repository content is not proof of
compatibility with an arbitrary stable compiler. Recheck documentation/version
alignment when this future work begins.

## Explicit language routing

The intended rule is:

> Use Mojo only when the user explicitly requests a Mojo implementation or is
> continuing a project already established as Mojo. Otherwise retain the normal
> Python app/game workflow.

Examples:

| User context | Expected behavior |
|---|---|
| “Build a game” | Existing Python framework selection |
| “Write a fractal renderer in Mojo” | Load the Mojo router and syntax reference; establish compatibility before execution |
| “Use Python, not Mojo” | Python; a mere occurrence of the word Mojo is not opt-in |
| “Run it” after an established Mojo project | Continue that project's language and normal execution policy |
| “Compare Python and Mojo” | Discussion/research; no implicit installation or execution |
| A project uses Modular Cloud for model access | No language opt-in inferred from the provider brand |

Keep language choice in project/session context so a follow-up does not silently
switch languages. An explicit user override takes precedence. If a requested
pure-Mojo app is not feasible, explain that result before proposing a hybrid;
do not label a Python-only implementation as Mojo.

Torque uses its own [libfx skill-loading adapter](../../engines/fx/worker.mjs),
which discovers `SKILL.md` files. Do not assume Codex-specific metadata such as an
`agents/openai.yaml` invocation flag enforces opt-in in this runtime. Validate the
actual router behavior. Any new compiler/build/run capability must respect both
the explicit language/project selection and existing tool authorization; a skill
description alone is not an execution permission boundary.

## Platform findings and compatibility gate

Read-only inspection of the validation board found Linux ARM64, a four-core
Qualcomm Kryo-V2/Cortex-A53-class processor, about 3.6 GiB usable RAM, and glibc
2.41. `mojo`, `pixi`, `uv` and a C compiler/linker were not found on its PATH.
That is a PATH observation, not a complete inventory of every possible location.

The [current Mojo requirements](https://mojolang.org/docs/requirements/) at review
specify ARM64 Neoverse N1 or newer and 8 GiB RAM for development, plus a C compiler
used as a linker. The UNO Q is therefore outside that documented development
baseline. Its compatible architecture name and glibc version are not sufficient
to establish compiler or generated-program compatibility. Conversely, the
development requirements alone do not prove every small generated binary will
fail to execute.

Separate these questions:

1. Can the compiler executable start on this CPU?
2. Can a minimal program compile/link within the available resources?
3. Can the generated program execute correctly on this board?
4. Can a useful app integrate with Torque's input/display/runtime lifecycle?

If native development is unsuitable, host-side compilation may be investigated
separately. [Mojo's compilation-target documentation](https://mojolang.org/docs/tools/compilation/)
describes CPU/target selection, object output and an external target-linker
requirement; cross-compilation is still developing. Query actual supported CPU
targets and verify runtime/library dependencies. A host compilation or generic
ARM64 object is not evidence of a runnable Cortex-A53/Linux application.

## Staged experiments

### A. Toolchain feasibility

After authorization, use an isolated project directory under `projects/` and a
reviewed minimal toolchain. Measure the actual package/storage requirements on
the destination filesystem. Prefer the Mojo-only path where supported rather
than pulling in the full MAX stack by default.

Bound compiler startup and compilation time/resource use. First try version and
target inspection, then a minimal CPU-only program with known output. Record
compiler/source identities, exit status, CPU target, required linker/runtime,
wall time and peak memory. Report an unsupported instruction, missing linker or
resource failure directly; do not silently downgrade the toolchain, modify the
active Torque environment, or install OS packages to hide it. Stop at an unmet
gate rather than repeatedly disturbing the running board.

### B. Correct CPU computation

Only after A passes, implement a small deterministic fractal or simulation kernel.
Compare its results with a Python reference before measuring speed. Distinguish
compile time, startup, steady-state computation, memory and end-to-end timing.
Published Mojo performance claims are not UNO Q measurements.

### C. Useful screen integration

An initial explicitly labelled hybrid could use Mojo for computation and the
existing Python pygame-ce/Raylib layer for rendering and `torque.input.Keypad`.
Validate the actual bridge, compatible Python/runtime versions, error propagation,
copy/interop costs and frame timing. A pure-Mojo rendering path is separate work.

Reuse [screen-game guidance](../../agent/skills/uno-q-screen-games/SKILL.md):
discover the current desktop, preserve rotation, open fullscreen by default with
a windowed option, use finite authorized trials, and retain **0 for exit**.
Check input changes, drawn state, disconnect behavior and resource cleanup.
No Mojo GPU/MAX/NPU capability on the Adreno is established by these CPU trials.
The closed GPU speech experiment remains closed.

### D. Agent routing and runtime acceptance

Exercise generic Python requests, explicit Mojo requests, negative mentions and
follow-ups using controlled prompts. Record which skill is loaded and what the
agent actually builds. Avoid assuming a skill-installation success proves useful
code generation or correct language routing.

The existing `run_program` interface accepts Python entrypoints. Native Mojo
builds/binaries therefore need a separately reviewed build/run integration or a
clearly scoped adapter that preserves the existing permission and process-lease
model. Do not hide arbitrary compilation or shell operations inside a Python
wrapper to evade approvals. Verify cancellation, timeouts, active-work update
exclusion and cleanup before declaring agent-managed Mojo execution supported.

## Rollout and acceptance

Keep experiments isolated from the active release, credentials and reference
examples. Compiler/linker or OS prerequisites need their own applicable
authorization. Do not cancel an active turn or managed program for installation
or a runtime update. Any eventual Torque application update uses the normal
reviewed external updater and preserves its configuration/boot protections.

Acceptance requires independently recorded passes for skill routing, compiled
correctness, actual UNO Q execution and input/display lifecycle. If only authoring
or host compilation works, expose that limitation explicitly rather than claiming
on-device support. A successful isolated prototype does not automatically make
Mojo the default language or justify installing the full upstream skill bundle.

**Next future milestone:** review current versions/requirements again and choose
the smallest bounded compatibility experiment. No implementation or installation
is requested by saving this design.
