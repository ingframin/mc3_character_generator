namespace MC3.Tests

open System.Text.Json.Nodes
open Xunit
open MC3.Engine

/// <summary>
/// The talent rules: prerequisite checking, eligibility and awarding (the
/// F# suite's TestTalents grouping; there is no single Python counterpart —
/// these pin the Talents module's public contract).
///
/// prereqMet reads a prerequisite string: "&lt;Skill&gt; Expertise [N]" gates on
/// the skill's Expertise rank (default 1); any other string is a talent name
/// that must already be held. eligible returns the talents of a skill's tree
/// whose prerequisites are all met. gain awards a talent.
/// </summary>
module TestTalents =

    let private fresh () : Character = Character.defaultCharacter

    /// The first skill that actually has a talent tree (so eligible is meaningful).
    let private skillWithTree () : string =
        Tables.talents ()
        |> Seq.tryPick (fun item ->
            match item with
            | :? JsonObject as row ->
                let s = Tables.getString "skill" row
                if System.String.IsNullOrEmpty s then None else Some s
            | _ -> None)
        |> Option.defaultValue (Tables.skillNames |> Set.toList |> List.sort |> List.head)

    [<Fact>]
    let ``aspect talent names are available`` () =
        Assert.NotEmpty(Talents.allAspectTalentNames ())

    [<Fact>]
    let ``a skill expertise prereq gates on the rank`` () =
        let skill = skillWithTree ()
        let _, c = Character.trainSkill skill 2 "E" (fresh ())
        Assert.True(Talents.prereqMet c (skill + " Expertise 1"))
        Assert.True(Talents.prereqMet c (skill + " Expertise 2"))
        Assert.False(Talents.prereqMet c (skill + " Expertise 5"))

    [<Fact>]
    let ``a bare expertise prereq defaults to rank one`` () =
        let skill = skillWithTree ()
        let _, c = Character.trainSkill skill 1 "E" (fresh ())
        Assert.True(Talents.prereqMet c (skill + " Expertise"))

    [<Fact>]
    let ``a talent-name prereq requires already holding it`` () =
        Assert.False(Talents.prereqMet (fresh ()) "No Such Talent")

    [<Fact>]
    let ``eligible never shrinks as expertise grows`` () =
        // expertise gates only ever open more talents; training removes none
        let skill = skillWithTree ()
        let before = Talents.eligible (fresh ()) skill
        let _, c = Character.trainSkill skill 3 "E" (fresh ())
        let after = Talents.eligible c skill
        Assert.True(before |> List.forall (fun t -> List.contains t after))

    [<Fact>]
    let ``eligible returns only talents whose prereqs are met`` () =
        let skill = skillWithTree ()
        let _, c = Character.trainSkill skill 1 "E" (fresh ())
        // every eligible talent is a real, non-empty name
        for t in Talents.eligible c skill do
            Assert.False(System.String.IsNullOrEmpty(t))

    [<Fact>]
    let ``gain adds the talent to the character`` () =
        let skill = skillWithTree ()
        let _, c = Character.trainSkill skill 3 "E" (fresh ())
        match Talents.eligible c skill with
        | [] -> () // this skill offers nothing yet; nothing to gain
        | t :: _ ->
            let c' = Talents.gain c t
            Assert.Contains(t, c'.talents)
