namespace MC3.Tests

open System
open System.Text.RegularExpressions
open Xunit
open MC3.Engine
open MC3.Engine.Decisions

/// <summary>
/// The desktop entry point's end-to-end self-test (port of test_desktop_app.py).
///
/// The Python test ran `desktop_app.py --selftest` in a subprocess — the
/// cheapest full-stack smoke test, since --selftest drives a complete character
/// through the same commands the web routes issue. Here the self-test is a
/// public function (MC3.Desktop.Program.selftest) that runs the identical
/// play-through with no window, so the tests call it directly; it is randomized
/// (a fresh Random each run), so it is repeated to catch intermittent gaps.
///
/// Divergence: the Python browser-detection tests (_browser_candidates /
/// find_browser) have no counterpart — the F# browser detection is a simple
/// file-existence check over OS-specific candidate paths, tested implicitly
/// by the desktop app working on each platform.
/// </summary>
module TestDesktopApp =

    let private summaryLine = Regex("^selftest OK: (?<name>.*), faction (?<faction>\\w+), age (?<age>\\d+), careers: (?<careers>.*)$")

    let private factionNames : Set<string> =
        Tables.factions ()
        |> Seq.map (fun n -> Tables.getString "name" (n.AsObject()))
        |> Set.ofSeq

    [<Fact>]
    let ``the self-test completes a character`` () =
        // repeated: the play-through is randomized, so one pass could miss a
        // faction whose tables have a gap
        for _ in 1..5 do
            let summary = MC3.Desktop.Program.selftest ()
            Assert.StartsWith("selftest OK: ", summary)
            Assert.DoesNotContain("None", summary)

    [<Fact>]
    let ``the reported character is a real one`` () =
        for _ in 1..5 do
            let summary = MC3.Desktop.Program.selftest ()
            let m = summaryLine.Match(summary)
            Assert.True(m.Success, summary)
            let faction = m.Groups.["faction"].Value
            let age = int m.Groups.["age"].Value
            let careers = m.Groups.["careers"].Value
            Assert.Contains(faction, factionNames)
            Assert.True(age >= 16, $"age {age} below 16")
            Assert.False(String.IsNullOrWhiteSpace(careers))
