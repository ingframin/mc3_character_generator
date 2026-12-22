namespace MC3.Tests

open Xunit
open MC3.Engine
open MC3.Engine.Decisions

/// <summary>
/// The free method (port of test_free_method.py). Under the free method every
/// table result is picked (none rolled, no Life-point costs); only the starting
/// attributes keep their own rules.
///
/// The Python file is a large scenario suite that drives whole play-throughs
/// with mocked dice. The F# port is pure, so these pin the contract at the
/// decision-registry level; the full free-method play-through is exercised
/// end-to-end by the Desktop self-test (which also runs free characters).
/// </summary>
module TestFreeMethod =

    let private freeChar () : Character = Character.init 0 false true false

    [<Fact>]
    let ``a free character is flagged free`` () =
        Assert.True((freeChar ()).free)
        Assert.False(Character.defaultCharacter.free)

    [<Fact>]
    let ``the registry still builds every step for a free character`` () =
        let c = freeChar ()
        for key in [ "d1"; "d2"; "d3"; "d4"; "d5"; "hub"; "career"; "iconic"; "d8" ] do
            let d = Registry.build key c 0
            Assert.Equal(key, d.key)
