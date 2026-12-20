namespace MC3.Tests

open Xunit
open MC3.Engine
open MC3.Engine.Decisions

/// <summary>
/// Regression tests for replay determinism (port of test_replay_determinism.py).
///
/// The archive rebuilds a character by replaying its recorded history onto a
/// fresh Character (Lifepath.fromDict), so a record must apply to the same
/// result no matter what the live session read in between. These pin the rules
/// that broke that invariant: reading a skill must not create an entry, and
/// computing choices must not mutate the character.
/// </summary>
module TestReplayDeterminism =

    [<Fact>]
    let ``reading an untrained skill creates no entry`` () =
        let c = Character.defaultCharacter
        let s = Character.skill "Ranged Weapons" c
        Assert.False(Map.containsKey "Ranged Weapons" c.skills)
        Assert.Equal(0, s.expertise)
        Assert.Equal(0, s.focus)

    [<Fact>]
    let ``reading an unknown skill is refused`` () =
        TestHelpers.throwsDecision (fun () -> Character.skill "Not A Skill" Character.defaultCharacter)
        |> ignore

    [<Fact>]
    let ``training stores the entry`` () =
        let c = Character.defaultCharacter
        let _, c = Character.trainSkill "Ranged Weapons" 1 "E" c
        Assert.Equal(1, (Character.skill "Ranged Weapons" c).expertise)
        let c = Character.bumpSkillFromZero "Mysticism" "F" c
        Assert.Equal(1, (Character.skill "Mysticism" c).focus)

    [<Fact>]
    let ``computing choices does not mutate the character`` () =
        // the Bauhaus Promotion specs read every skill; that must not add
        // entries (it used to, making the lp_skills options depend on how
        // often the page had been rendered)
        let c = Character.defaultCharacter
        let c = { c with faction = Some "Bauhaus" }
        let c = { c with bauhaus = { c.bauhaus with promotions = 3 } }
        let decision = D8FinalCustomisation.decision
        let ctx =
            { character = c
              state = DecisionState.initial
              rng = System.Random(0)
              initialLp = 12 }
        let before = c.skills
        let specs1 = decision.choices |> Option.map (fun f -> f ctx) |> Option.defaultValue []
        let specs2 = decision.choices |> Option.map (fun f -> f ctx) |> Option.defaultValue []
        Assert.Equal<Map<string, Skill>>(before, c.skills)
        Assert.Equal<ChoiceSpec list>(specs1, specs2)
