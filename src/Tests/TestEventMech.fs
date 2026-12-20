namespace MC3.Tests

open System
open System.Text.Json.Nodes
open Xunit
open MC3.Engine
open MC3.Engine.Decisions

/// <summary>
/// The event-mech resolver (the F# suite's TestEventMech grouping).
///
/// EventMech.resolveMechRandom resolves the random parts of a career-event
/// "mech" against a result builder, accumulating age dice into `resolved` so
/// replay stays deterministic. The Python side tests this through the career
/// roller with mocked dice; here we pin the resolver's basic contract directly.
/// The full mech behaviour is exercised through TestCareerEvents (event_mech
/// presence) and the Desktop self-test.
/// </summary>
module TestEventMech =

    [<Fact>]
    let ``resolving an empty mech yields an empty result`` () =
        let resolved = JsonObject()
        let mech = JsonObject()
        let out = EventMech.resolveMechRandom (Random(0)) mech resolved
        Assert.NotNull(out)
        Assert.Equal(0, out.Count)

    [<Fact>]
    let ``the heretic promote hook is registrable`` () =
        // the hook starts empty and accepts a registration (the Heretic module
        // registers the real one from its do binding)
        EventMech.registerHereticPromote (fun c _ -> c)
        // no assertion on the private cell; this simply proves the registration
        // entry point is callable and does not throw
        Assert.True(true)
