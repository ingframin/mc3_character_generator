namespace MC3.Tests

open System.Collections.Generic
open Xunit
open MC3.Engine

/// <summary>
/// The cross-cutting book rules that live on Character (port of
/// test_data_model.py).
///
/// Training caps, signature skills, Life point spending, the earnings floors
/// and the status helpers are read by nearly every decision, so an error here
/// shows up as a silently wrong sheet rather than a crash. These tests pin each
/// rule on its own, with no decisions involved.
///
/// The Python Character is mutable (methods mutate in place); the F# port is
/// immutable, so each method is a pure function returning a new Character —
/// `trainSkill` also returns the ranks applied. The rules and error messages
/// are identical.
/// </summary>
module TestDataModel =

    /// The n-th skill name, sorted (mirrors the Python some_skill helper).
    let private someSkill (exclude: int) : string =
        Tables.skillNames |> Set.toList |> List.sort |> List.item exclude

    let private fresh () : Character = Character.defaultCharacter

    // ------------------------------------------------------------------
    // Attributes
    // ------------------------------------------------------------------

    [<Fact>]
    let ``attributes come from the table`` () =
        let expected =
            Tables.attributes ()
            |> Seq.map (fun a ->
                let row = a.AsObject()
                Tables.getString "name" row, Tables.getInt "value" row)
            |> Map.ofSeq
        Assert.Equal<Map<string, int>>(expected, (fresh ()).attributes)

    [<Fact>]
    let ``raise attribute adds the amount`` () =
        let c = fresh ()
        let before = Character.attr "Physique" c
        let c' = Character.raiseAttribute "Physique" 1 c
        Assert.Equal(before + 1, Character.attr "Physique" c')

    [<Fact>]
    let ``raise attribute refuses an unknown name`` () =
        let ex = TestHelpers.throwsDecision (fun () -> Character.raiseAttribute "Charisma" 1 (fresh ()))
        Assert.Equal("Unknown attribute: Charisma", ex.Message)

    [<Fact>]
    let ``attr of an unknown name is a key error`` () =
        Assert.Throws<KeyNotFoundException>(System.Action(fun () -> Character.attr "Charisma" (fresh ()) |> ignore))
        |> ignore

    // ------------------------------------------------------------------
    // Skill reads
    // ------------------------------------------------------------------

    [<Fact>]
    let ``reading an untrained skill does not store it`` () =
        let c = fresh ()
        let s = Character.skill (someSkill 0) c
        Assert.Equal(0, s.expertise)
        Assert.Equal(0, s.focus)
        Assert.False(s.signature)
        Assert.Empty(c.skills)

    [<Fact>]
    let ``reading an unknown skill is a rule error`` () =
        TestHelpers.throwsDecision (fun () -> Character.skill "Not A Skill" (fresh ())) |> ignore

    [<Fact>]
    let ``training stores the entry`` () =
        let name = someSkill 0
        let _, c' = Character.trainSkill name 1 "E" (fresh ())
        Assert.True(Map.containsKey name c'.skills)

    // ------------------------------------------------------------------
    // Training
    // ------------------------------------------------------------------

    [<Fact>]
    let ``the first rank always goes to expertise`` () =
        // even when the caller asks for Focus
        let name = someSkill 0
        let _, c' = Character.trainSkill name 1 "F" (fresh ())
        let s = c'.skills.[name]
        Assert.Equal(1, s.expertise)
        Assert.Equal(0, s.focus)

    [<Fact>]
    let ``later ranks follow the assignment`` () =
        let name = someSkill 0
        let _, c1 = Character.trainSkill name 1 "E" (fresh ())
        let _, c2 = Character.trainSkill name 1 "F" c1
        let s = c2.skills.[name]
        Assert.Equal(1, s.expertise)
        Assert.Equal(1, s.focus)

    [<Fact>]
    let ``focus stops at the cap and then expertise grows`` () =
        let name = someSkill 0
        let _, c1 = Character.trainSkill name 1 "E" (fresh ())
        let applied, c2 = Character.trainSkill name 4 "F" c1
        let s = c2.skills.[name]
        // focus caps at 3, the rest spills into expertise
        Assert.Equal(3, s.focus)
        Assert.Equal(2, s.expertise)
        Assert.Equal(4, applied)

    [<Fact>]
    let ``a rank past both caps is lost and noted`` () =
        // 0/0 fills exactly 6 ranks (3 expertise + 3 focus), so the 7th is lost
        let name = someSkill 0
        let applied, c' = Character.trainSkill name 7 "E" (fresh ())
        Assert.Equal(6, applied)
        let s = c'.skills.[name]
        Assert.Equal(3, s.expertise)
        Assert.Equal(3, s.focus)
        let lost = c'.notes |> List.filter (fun n -> n.Contains("training rank lost"))
        Assert.Equal<string list>(
            [ $"{name}: training rank lost (at cap)" ], lost)

    [<Fact>]
    let ``only one note is written however many ranks are lost`` () =
        let name = someSkill 0
        let _, c' = Character.trainSkill name 20 "E" (fresh ())
        Assert.Equal(1, c'.notes.Length)

    [<Fact>]
    let ``the rank count returned is what was applied`` () =
        let applied, _ = Character.trainSkill (someSkill 0) 10 "E" (fresh ())
        Assert.Equal(6, applied) // 3 expertise + 3 focus

    [<Fact>]
    let ``training an unknown skill is a rule error`` () =
        TestHelpers.throwsDecision (fun () -> Character.trainSkill "Not A Skill" 1 "E" (fresh ())) |> ignore

    // ------------------------------------------------------------------
    // Bump from zero
    // ------------------------------------------------------------------

    [<Fact>]
    let ``the default target is expertise`` () =
        let name = someSkill 0
        let c' = Character.bumpSkillFromZero name "E" (fresh ())
        Assert.Equal(1, c'.skills.[name].expertise)

    [<Fact>]
    let ``focus can be raised first`` () =
        let name = someSkill 0
        let c' = Character.bumpSkillFromZero name "F" (fresh ())
        let s = c'.skills.[name]
        Assert.Equal(0, s.expertise)
        Assert.Equal(1, s.focus)

    [<Fact>]
    let ``bumping a rank that is already there is refused`` () =
        // the guard is per dimension: each target refuses only its own rank
        let name = someSkill 0
        let _, c1 = Character.trainSkill name 1 "E" (fresh ())
        TestHelpers.throwsDecision (fun () -> Character.bumpSkillFromZero name "E" c1) |> ignore
        let c2 = Character.bumpSkillFromZero name "F" c1
        TestHelpers.throwsDecision (fun () -> Character.bumpSkillFromZero name "F" c2) |> ignore

    // ------------------------------------------------------------------
    // Signature skills
    // ------------------------------------------------------------------

    [<Fact>]
    let ``a signature skill needs expertise`` () =
        TestHelpers.throwsDecision (fun () -> Character.nominateSignature (someSkill 0) (fresh ())) |> ignore

    [<Fact>]
    let ``nominating grants a rank and raises the cap`` () =
        let name = someSkill 0
        let _, c1 = Character.trainSkill name 1 "E" (fresh ())
        let c2 = Character.nominateSignature name c1
        let s = c2.skills.[name]
        Assert.True(s.signature)
        Assert.Equal(2, s.expertise)

    [<Fact>]
    let ``a skill can only be nominated once`` () =
        let name = someSkill 0
        let _, c1 = Character.trainSkill name 1 "E" (fresh ())
        let c2 = Character.nominateSignature name c1
        TestHelpers.throwsDecision (fun () -> Character.nominateSignature name c2) |> ignore

    [<Fact>]
    let ``three signature skills are the maximum`` () =
        let names = [ 0..3 ] |> List.map someSkill
        let c =
            (fresh (), names |> List.truncate 3)
            ||> List.fold (fun c name ->
                let _, c' = Character.trainSkill name 1 "E" c
                Character.nominateSignature name c')
        Assert.Equal(3, (Character.signatureSkills c).Length)
        let _, c' = Character.trainSkill names.[3] 1 "E" c
        let ex = TestHelpers.throwsDecision (fun () -> Character.nominateSignature names.[3] c')
        Assert.Contains("three", ex.Message)

    [<Fact>]
    let ``a signature skill trains to five`` () =
        let name = someSkill 0
        let _, c1 = Character.trainSkill name 1 "E" (fresh ())
        let c2 = Character.nominateSignature name c1
        let _, c3 = Character.trainSkill name 20 "E" c2
        let s = c3.skills.[name]
        Assert.Equal(5, s.expertise)
        Assert.Equal(5, s.focus)

    [<Fact>]
    let ``a plain skill trains to three`` () =
        let name = someSkill 1
        let _, c' = Character.trainSkill name 6 "E" (fresh ())
        let s = c'.skills.[name]
        Assert.Equal(3, s.expertise)
        Assert.Equal(3, s.focus)

    // ------------------------------------------------------------------
    // Life points
    // ------------------------------------------------------------------

    [<Fact>]
    let ``spending reduces the pool`` () =
        let c = Character.init 3 false false false
        let c' = Character.spendLp 2 "something" c
        Assert.Equal(1, c'.lifePoints)

    [<Fact>]
    let ``spending more than available is refused`` () =
        let c = Character.init 3 false false false
        let ex = TestHelpers.throwsDecision (fun () -> Character.spendLp 4 "an education" c)
        Assert.Equal("Not enough Life points (3 left) for an education", ex.Message)
        Assert.Equal(3, c.lifePoints)

    [<Fact>]
    let ``spending exactly what is left is allowed`` () =
        let c = Character.init 3 false false false
        let c' = Character.spendLp 3 "something" c
        Assert.Equal(0, c'.lifePoints)

    // ------------------------------------------------------------------
    // Earnings
    // ------------------------------------------------------------------

    [<Fact>]
    let ``the floor never lowers the rating`` () =
        let c = fresh () |> Character.earningsFloor 4 |> Character.earningsFloor 2
        Assert.Equal(4, c.earningsRating)

    [<Fact>]
    let ``adjusting awards and keeps the rating non-negative`` () =
        let c = fresh () |> Character.adjustEarnings 3 None
        Assert.Equal(3, c.earningsRating)
        let c' = c |> Character.adjustEarnings -5 None
        Assert.Equal(0, c'.earningsRating)

    [<Fact>]
    let ``adjusting honours a cap`` () =
        let c = fresh () |> Character.adjustEarnings 9 (Some 4)
        Assert.Equal(4, c.earningsRating)

    [<Fact>]
    let ``capping only lowers`` () =
        let c = fresh () |> Character.earningsFloor 2 |> Character.capEarnings 5
        Assert.Equal(2, c.earningsRating)
        let c' = c |> Character.capEarnings 1
        Assert.Equal(1, c'.earningsRating)

    // ------------------------------------------------------------------
    // Bookkeeping lists
    // ------------------------------------------------------------------

    [<Fact>]
    let ``languages equipment and traits are deduplicated`` () =
        let c =
            fresh ()
            |> Character.addLanguage "Thing" |> Character.addLanguage "Thing"
            |> Character.addEquipment "Thing" |> Character.addEquipment "Thing"
            |> Character.addTrait "Thing" |> Character.addTrait "Thing"
        Assert.Equal<string list>([ "Thing" ], c.languages)
        Assert.Equal<string list>([ "Thing" ], c.equipment)
        Assert.Equal<string list>([ "Thing" ], c.traits)

    [<Fact>]
    let ``empty equipment and traits are ignored`` () =
        let c = fresh () |> Character.addEquipment "" |> Character.addTrait ""
        Assert.Empty(c.equipment)
        Assert.Empty(c.traits)

    [<Fact>]
    let ``assets and log are appended`` () =
        let c = fresh () |> Character.addAssets "a flat" |> Character.log "something happened"
        Assert.Equal<string list>([ "a flat" ], c.assetNotes)
        Assert.Contains("something happened", c.background)

    [<Fact>]
    let ``log records into the state journals too`` () =
        // the states append to the same list, so the sheet shows one timeline
        let c = fresh () |> Character.addFame 1
        Assert.Contains("Fame +1 (now 1)", c.background)

    // ------------------------------------------------------------------
    // Status helpers
    // ------------------------------------------------------------------

    [<Fact>]
    let ``a status change is logged once`` () =
        let c = fresh () |> Character.setStatus "Working Middle" |> Character.setStatus "Working Middle"
        let changed = c.background |> List.filter (fun l -> l.Contains("Social status changed"))
        Assert.Equal(1, changed.Length)
        Assert.Contains("None -> Working Middle", changed.[0])

    [<Fact>]
    let ``status rank uses the faction ladder`` () =
        let c = { fresh () with faction = Some "Capitol"; socialStatus = Some "Capitalist Class" }
        Assert.Equal(5, Character.statusRank c)

    [<Fact>]
    let ``status rank of an unknown status is minus one`` () =
        let c = { fresh () with faction = Some "Capitol"; socialStatus = Some "Landed Gentry" }
        Assert.Equal(-1, Character.statusRank c)

    [<Fact>]
    let ``caste is derived from the status`` () =
        Assert.Equal(Some "samurai", Character.caste { fresh () with socialStatus = Some "Samurai Lord" })
        Assert.Equal(Some "commoner", Character.caste { fresh () with socialStatus = Some "Commoner: Worker" })
        Assert.Equal(None, Character.caste { fresh () with socialStatus = Some "Working Middle" })

    [<Fact>]
    let ``nobility is a bauhaus question`` () =
        Assert.True(Character.isNoble { fresh () with socialStatus = Some "Noble: Great House" })
        Assert.False(Character.isNoble { fresh () with socialStatus = Some "Capitalist Class" })

    [<Fact>]
    let ``shifting moves along the caste ladder`` () =
        let c = { fresh () with socialStatus = Some "Samurai (Low Shareholder)" } |> Character.shiftStatus 1
        Assert.Equal(Some "Samurai (High Shareholder)", c.socialStatus)

    [<Fact>]
    let ``shifting is clamped at both ends`` () =
        let top = { fresh () with socialStatus = Some "Samurai Lord" } |> Character.shiftStatus 3
        Assert.Equal(Some "Samurai Lord", top.socialStatus)
        let bottom = { fresh () with socialStatus = Some "Samurai: Ronin/Life" } |> Character.shiftStatus -3
        Assert.Equal(Some "Samurai: Ronin/Life", bottom.socialStatus)

    [<Fact>]
    let ``shifting an off-ladder status does nothing`` () =
        let c = { fresh () with socialStatus = Some "Working Middle" } |> Character.shiftStatus 1
        Assert.Equal(Some "Working Middle", c.socialStatus)

    [<Fact>]
    let ``demoting walks the bauhaus ladder to thrall`` () =
        let c = { fresh () with socialStatus = Some "Commoner" } |> Character.demoteStatus
        Assert.Equal(Some "Thrall", c.socialStatus)
        let c' = c |> Character.demoteStatus
        Assert.Equal(Some "Thrall", c'.socialStatus)

    [<Fact>]
    let ``demoting off the ladder does nothing`` () =
        let c = { fresh () with socialStatus = Some "Elite" } |> Character.demoteStatus
        Assert.Equal(Some "Elite", c.socialStatus)

    // ------------------------------------------------------------------
    // Affiliation and clan
    // ------------------------------------------------------------------

    [<Fact>]
    let ``the event faction falls back to the birth faction`` () =
        let c = { fresh () with faction = Some "Bauhaus" }
        Assert.Equal(Some "Bauhaus", Character.eventFaction c)

    [<Fact>]
    let ``an affiliation replaces the event faction`` () =
        let c = { fresh () with faction = Some "Bauhaus" } |> Character.adoptAffiliation "Brotherhood"
        Assert.Equal(Some "Brotherhood", Character.eventFaction c)

    [<Fact>]
    let ``adopting the same affiliation twice logs once`` () =
        let c = fresh () |> Character.adoptAffiliation "Cartel" |> Character.adoptAffiliation "Cartel"
        let lines = c.background |> List.filter (fun l -> l.StartsWith("Affiliation:"))
        Assert.Equal(1, lines.Length)

    [<Fact>]
    let ``clan is the imperial clan`` () =
        Assert.Equal(None, Character.clan (fresh ()))
        let c = fresh () |> Character.setClan "Von Hölle" "House" true
        Assert.Equal(Some "Von Hölle", Character.clan c)

    // ------------------------------------------------------------------
    // Fresh character
    // ------------------------------------------------------------------

    [<Fact>]
    let ``a fresh character has no skills or talents`` () =
        let c = fresh ()
        Assert.Empty(c.skills)
        Assert.Empty(c.talents)
        Assert.Empty(c.careers)

    [<Fact>]
    let ``a fresh skill defaults`` () =
        // Python: Skill("Physique") builds the dataclass with only a name, the
        // rest defaulting to 0/0/False. The F# Skill is a record with no
        // partial construction, so this pins the field defaults the suite
        // relies on (and that Character.skill uses for untrained skills).
        let s : Skill = { name = "Physique"; expertise = 0; focus = 0; signature = false }
        Assert.Equal(0, s.expertise)
        Assert.Equal(0, s.focus)
        Assert.False(s.signature)
