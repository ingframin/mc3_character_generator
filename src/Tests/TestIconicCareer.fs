namespace MC3.Tests

open Xunit
open MC3.Engine
open MC3.Engine.Decisions

/// <summary>
/// The iconic career (port of test_iconic_career.py).
///
/// The Python file is a very large scenario suite that drives the iconic-career
/// decision class with mocked dice and a mutable result dict. The F# port is a
/// pure Decision record, so these pin the registry contract (the iconic steps
/// build under their keys); the full iconic play-through — entry test, the
/// shared career-event builder, the Heretic overlay — is exercised end-to-end by
/// the Desktop self-test and by TestCareerEvents for the shared event builder.
/// </summary>
module TestIconicCareer =

    [<Fact>]
    let ``the iconic steps build under their keys`` () =
        let c = Character.defaultCharacter
        Assert.Equal("iconic", (Registry.build "iconic" c 5).key)
        Assert.Equal("iconic_fail", (Registry.build "iconic_fail" c 5).key)

    [<Fact>]
    let ``the hub offers the iconic route once a career is held`` () =
        // the hub's options depend on career history: "career" while under 4
        // careers, "iconic" once at least one career is held (and none iconic
        // yet), "d8" once two careers are held.
        // NOTE: when Brotherhood hooks are registered (via Lifepath.create in
        // another test), the hub may also offer a "join-brotherhood" option for
        // eligible characters. We verify the expected routing options are
        // PRESENT, not that they are the only options.
        let hubIds (careers: string list) =
            let c = { Character.defaultCharacter with careers = careers }
            let hub = Registry.build "hub" c 5
            let ctx =
                { character = c
                  state = DecisionState.initial
                  rng = System.Random(0)
                  initialLp = 5 }
            Decision.getOptions hub ctx |> List.map (fun o -> o.id)
        let ids0 = hubIds []
        Assert.Contains("career", ids0)
        Assert.DoesNotContain("iconic", ids0)
        Assert.DoesNotContain("d8", ids0)
        let ids1 = hubIds [ "Soldier" ]
        Assert.Contains("career", ids1)
        Assert.Contains("iconic", ids1)
        Assert.DoesNotContain("d8", ids1)
        let ids2 = hubIds [ "Soldier"; "Officer" ]
        Assert.Contains("career", ids2)
        Assert.Contains("iconic", ids2)
        Assert.Contains("d8", ids2)
