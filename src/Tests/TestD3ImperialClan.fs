namespace MC3.Tests

open System
open Xunit
open MC3.Engine
open MC3.Engine.Decisions

/// <summary>
/// The Imperial clan decision (Decision 3 for the Imperial source book) — port
/// of test_d3_imperial_clan.py.
///
/// It replaces the social-status table with the Clan Table. The Python tests
/// drive the decision class's internals (mutable result dict, mocked d20); the
/// F# port is a pure Decision record, so these tests drive it through the public
/// Registry/Decision API with a seeded rng — the clan behaviour and the option
/// contract are identical.
/// </summary>
module TestD3ImperialClan =

    let private imperialChar () : Character =
        { Character.defaultCharacter with faction = Some "Imperial" }

    let private ctx (c: Character) : DecisionContext =
        { character = c
          state = DecisionState.initial
          rng = Random(0)
          initialLp = 5 }

    [<Fact>]
    let ``decision three for an imperial keeps the step key`` () =
        let d = Registry.build "d3" (imperialChar ()) 5
        Assert.Equal("d3", d.key)

    [<Fact>]
    let ``every clan is an option except choose one, all cost one lp`` () =
        let c = imperialChar ()
        let d = Registry.build "d3" c 5
        let options = Decision.getOptions d (ctx c)
        Assert.NotEmpty(options)
        Assert.True(options |> List.forall (fun o -> o.lp = 1))
        Assert.False(options |> List.exists (fun o -> o.id.Contains("Choose One") || o.label.Contains("Choose One")))

    [<Fact>]
    let ``a non-imperial faction gets a different decision three`` () =
        // the clan decision is only for Imperials; a Capitol character gets
        // the Capitol social-status decision under the same step key
        let capitol = { Character.defaultCharacter with faction = Some "Capitol" }
        let imperial = Registry.build "d3" (imperialChar ()) 5
        let capitolD = Registry.build "d3" capitol 5
        Assert.Equal("d3", capitolD.key)
        // different decision values (different option sets)
        let imperialOpts = Decision.getOptions imperial (ctx (imperialChar ())) |> List.map (fun o -> o.id)
        let capitolOpts = Decision.getOptions capitolD (ctx capitol) |> List.map (fun o -> o.id)
        Assert.NotEqual<string list>(imperialOpts, capitolOpts)
