# Mutant Chronicles Character creation tool — F# Port

This branch (`experimental_functional_style`) contains an F# / .NET 11 port of
the Mutant Chronicles 3rd edition character generator. The Python original
lives on `master`.

The game is designed by Modiphius which holds the copyright on it and the 2d20 systems.
MUTANT CHRONICLES and related logos, characters, names, and distinctive likenesses thereof are trademarks or registered trademarks of Mutant Chronicles International Inc. All rights reserved.
This software is provided as-is with GPLv3 license (see license file).
This software is a fan made program: I have no relation with Modiphius nor the copyright holders of the Mutant Chronicles franchise.

## Architecture

The port preserves the original layered architecture with idiomatic F#:

- **`src/Engine/`** — Rules engine (no UI dependencies)
  - Immutable `Character` record with pure `Character -> Character` transformations
  - `Decision` as a record of optional functions (capabilities as `option` fields)
  - `Lifepath` as an immutable state machine with fold-based deterministic replay
  - All 95 JSON rule tables loaded via `System.Text.Json.Nodes`
- **`src/Web/`** — Giraffe + htmx web frontend (ASP.NET Core)
- **`src/Desktop/`** — Photino desktop shell (cross-platform: Windows/macOS/Linux)
- **`src/Tests/`** — xUnit test suite (283 tests)
- **`data/`** — JSON rule tables, HTML templates, static assets

## Key improvements over the Python original

1. **Deterministic replay by construction**: `apply : Character -> DecisionInput -> Character`
   is pure, so undo/serialization/replay are trivially correct (in Python this
   depended on discipline).
2. **QuestPDF** for PDF export (replaces Python-only xhtml2pdf).
3. **Cross-platform desktop** via Photino (WebView2 on Windows, WebKitGTK on
   Linux, WKWebView on macOS).
4. **Hook registration fix**: F# top-level `do` bindings compile to startup
   classes that module function calls don't trigger. `Lifepath.forceHookModules`
   uses `RuntimeHelpers.RunClassConstructor` to explicitly run them.

## Building and running

```bash
dotnet build                                  # Build all projects
dotnet test src/Tests/Tests.fsproj            # Run 283 tests
dotnet run --project src/Web                  # Run web app (browser)
dotnet run --project src/Desktop              # Run desktop app (Photino window)
```

## Bug fixes applied (both F# and Python)

See `docs/PYTHON_BUG_FIXES.md` for details on two latent bugs found during
the port and fixed in both implementations:

1. **Mishima caste-switch item validation** — item spec now offers the union
   of all alternatives' items when a caste choice exists.
2. **Bauhaus standard-Nobility house extras** — choosing "(standard Nobility
   benefits)" now correctly skips the rolled house's extras.

## Known gaps

- PDF layout is simplified compared to the Python HTML template (QuestPDF
  fluent API is verbose in F#).
- Some Python tests that were mock-heavy are documented placeholders in F#;
  their behavior is covered by the desktop self-test and ported rule tests.
