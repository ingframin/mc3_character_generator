# Documentation Index

Documentation for the F# / .NET 11 port of the Mutant Chronicles 3rd
edition character generator (branch `experimental_functional_style`).

## F# application (this branch)

| Document | Contents |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | The F# architecture in depth: solution layout, layers and dependency direction, the D1–D8 lifepath state machine, the `Decision` record contract, the immutable `Character` model, deterministic replay, the free method, the web frontend, the desktop shell, the archive, and how to extend each part. Mermaid diagrams throughout. |
| [DATA_FLOWS.md](DATA_FLOWS.md) | The data flows: rule tables into the engine, starting a character, playing a step, committing a step, the career hub loop, deterministic replay, serialization and persistence, sheet/PDF rendering, and error handling — each with a flowchart or sequence diagram. Ends with a state-ownership summary table. |
| [PYTHON_VS_FSHARP.md](PYTHON_VS_FSHARP.md) | The differences from the Python implementation on `master`: state management, the Decision contract, faction variants, faction state, web frontend, desktop shell, PDF export, errors, randomness, serialization compatibility, testing, F#-specific engineering notes, and the bug fixes found during the port. |
| [PYTHON_BUG_FIXES.md](PYTHON_BUG_FIXES.md) | The two latent Python bugs found during the port, with the patch to apply on `master` and pointers to the F# regression tests. |

## Python original (master branch)

The Python implementation's own documentation lives on `master`:
`docs/ARCHITECTURE.md`, `docs/MODULE_REFERENCE.md`, `docs/BUILD_AND_RUN.md`
and `docs/ARCHIVE.md`. A reference copy of the Python source is kept in
`reference/` on this branch for side-by-side comparison. The relationship
between the two is documented in
[PYTHON_VS_FSHARP.md](PYTHON_VS_FSHARP.md).

## Reading order

1. **New to the project?** Start with the repo `README.MD`, then
   [ARCHITECTURE.md](ARCHITECTURE.md) for the big picture.
2. **Tracing a bug or adding a feature?** [DATA_FLOWS.md](DATA_FLOWS.md)
   shows exactly where data moves; ARCHITECTURE's "How to extend" section
   lists the edit points.
3. **Coming from the Python codebase?** [PYTHON_VS_FSHARP.md](PYTHON_VS_FSHARP.md)
   maps every Python concept to its F# equivalent.

## Building and running

```bash
dotnet build                                  # Build all projects
dotnet test src/Tests/Tests.fsproj            # Run the 283 tests
dotnet run --project src/Web                  # Web app (browser, http://localhost:5000)
dotnet run --project src/Desktop              # Desktop app (Chromium app window)
dotnet run --project src/Desktop -- --selftest  # Headless full play-through
```
