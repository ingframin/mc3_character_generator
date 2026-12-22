namespace MC3.Tests

open System
open System.Runtime.CompilerServices
open System.Text.Json.Nodes
open Xunit
open MC3.Engine
open MC3.Engine.Decisions

/// <summary>
/// The career-event builder shared by the primary career and the iconic career
/// (port of test_career_events.py).
///
/// A career phase and a passed iconic entry test both roll 2d20 on the
/// faction's career event table. That used to be two implementations, and the
/// iconic one had drifted: it skipped the Heretic's phase event. These tests
/// pin the shared builder (CareerRolling.eventFor/rollEvent) and that the
/// Heretic phase event goes through it.
///
/// Divergence: the Python tests mock.patch the d20 function and mutate a
/// decision's result dict; the F# port is pure and takes a seeded Random, so
/// the tests drive eventFor with a given roll (deterministic) and a seeded rng
/// for the sub-rolls, asserting fields and key presence rather than exact die
/// faces. The "iconic career calls the shared builder" test is structural in
/// Python (it mocks event_for); in F# the iconic career calls the same
/// CareerRolling functions, which the Desktop self-test play-throughs exercise
/// end-to-end.
/// </summary>
module TestCareerEvents =

    let private character (faction: string) : Character =
        { Character.defaultCharacter with faction = Some faction }

    let private rng () = Random(0)

    /// Force an F# module's top-level `do` bindings to run. The bindings live
    /// in the module's <StartupCode$...>.$Name class, which is separate from
    /// the module's function class — calling a module function (e.g.
    /// Heretic.isHeretic) does not run them, so the startup class constructor
    /// is run explicitly. This is what registers the CareerHooks the
    /// Heretic/Brotherhood rules plug into.
    let private runModuleInit (moduleName: string) =
        let t =
            typeof<Character>.Assembly.GetTypes()
            |> Array.find (fun t -> t.Name = "$" + moduleName)
        RuntimeHelpers.RunClassConstructor(t.TypeHandle)

    // ------------------------------------------------------------------
    // eventFor (a given 2d20 roll)
    // ------------------------------------------------------------------

    [<Fact>]
    let ``the given roll is used without rolling again`` () =
        let ev = CareerRolling.eventFor (rng ()) (character "Capitol") (JsonObject()) 7 true
        Assert.Equal(7, Tables.getInt "event_roll" ev)

    [<Fact>]
    let ``the event fields come from the faction table`` () =
        let c = character "Capitol"
        let ev = CareerRolling.eventFor (rng ()) c (JsonObject()) 4 true
        let expected = Tables.careerEventFor 4 (Some "Capitol")
        Assert.Equal(4, Tables.getInt "event_roll" ev)
        Assert.Equal(Tables.getString "event" expected, Tables.getString "event" ev)
        Assert.Equal(Tables.getString "effects" expected, Tables.getString "event_effects" ev)

    [<Fact>]
    let ``the affiliation chooses the event table`` () =
        let c = { character "Capitol" with affiliation = Some "Bauhaus" }
        let ev = CareerRolling.eventFor (rng ()) c (JsonObject()) 2 true
        let bauhausRow = Tables.careerEventFor 2 (Some "Bauhaus")
        Assert.Equal(Tables.getString "event" bauhausRow, Tables.getString "event" ev)

    [<Fact>]
    let ``a mishima character also rolls the persecution check`` () =
        let ev = CareerRolling.eventFor (rng ()) (character "Mishima") (JsonObject()) 2 true
        Assert.True(ev.ContainsKey("persecution_roll"))

    [<Fact>]
    let ``other factions do not roll a persecution check`` () =
        let ev = CareerRolling.eventFor (rng ()) (character "Capitol") (JsonObject()) 2 true
        Assert.False(ev.ContainsKey("persecution_roll"))

    // ------------------------------------------------------------------
    // Event mechs
    // ------------------------------------------------------------------

    [<Fact>]
    let ``an event without a mech records none`` () =
        // Capitol roll 9 ("Fired") is a plain text-only event
        let ev = CareerRolling.eventFor (rng ()) (character "Capitol") (JsonObject()) 9 true
        Assert.False(ev.ContainsKey("event_mech"))

    [<Fact>]
    let ``an event with a mech records it`` () =
        // Capitol roll 2 carries a trait mech
        let ev = CareerRolling.eventFor (rng ()) (character "Capitol") (JsonObject()) 2 true
        Assert.True(ev.ContainsKey("event_mech"))

    // ------------------------------------------------------------------
    // The Heretic phase event rides along
    // ------------------------------------------------------------------

    [<Fact>]
    let ``a heretic records his phase event inside the career event`` () =
        let c = { character "Capitol" with affiliation = Some "Heretic" }
        runModuleInit "Heretic" // run the do bindings that register the hook
        let ev = CareerRolling.eventFor (rng ()) c (JsonObject()) 2 true
        Assert.True(ev.ContainsKey("heretic_dice"))

    [<Fact>]
    let ``a non-heretic records no heretic keys`` () =
        runModuleInit "Heretic" // ensure module init
        let ev = CareerRolling.eventFor (rng ()) (character "Capitol") (JsonObject()) 2 true
        Assert.False(ev.ContainsKey("heretic_dice"))

    // ------------------------------------------------------------------
    // rollEvent (rolls the 2d20 itself)
    // ------------------------------------------------------------------

    [<Fact>]
    let ``the event roll is the sum of two d20`` () =
        let ev = CareerRolling.rollEvent (rng ()) (character "Capitol") (JsonObject()) None true
        let roll = Tables.getInt "event_roll" ev
        Assert.True(roll >= 2 && roll <= 40, $"event_roll {roll} outside 2..40")
        // and it matches the table row for that roll
        let expected = Tables.careerEventFor roll (Some "Capitol")
        Assert.Equal(Tables.getString "event" expected, Tables.getString "event" ev)
