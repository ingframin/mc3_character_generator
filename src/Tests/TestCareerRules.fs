namespace MC3.Tests

open Xunit
open MC3.Engine
open MC3.Engine.Decisions

/// <summary>
/// Career history: what counts as the character's current Primary Career (port
/// of test_career_rules.py).
///
/// Two factions lock a career phase to "your current career" and each used to
/// keep its own walk back through the career list. lastPrimary is now the one
/// rule: skip the iconic career and the names the faction records as
/// non-careers (unemployment, Pilgrim years). These tests pin it and the
/// Bauhaus lock built on it.
///
/// Divergence: Python's last_primary defaulted its skipped-names argument to
/// {"Unemployed"}; the F# lastPrimary takes the skipped list explicitly (each
/// caller passes the names its own source book records), so the tests pass it
/// explicitly. The Whitestar phase's _unemployment_alternatives is private in
/// the F# port, so that part is exercised indirectly through the career
/// decision and the Desktop self-test play-throughs rather than called here.
/// </summary>
module TestCareerRules =

    let private characterWith (careers: string list) (faction: string) (iconic: string option) : Character =
        { Character.defaultCharacter with
            faction = Some faction
            careers = careers
            iconicCareer = iconic }

    let private bauhaus (careers: string list) = characterWith careers "Bauhaus" None

    // ------------------------------------------------------------------
    // lastPrimary
    // ------------------------------------------------------------------

    [<Fact>]
    let ``no careers is nothing`` () =
        Assert.Equal(None, CareerRules.lastPrimary (bauhaus []) [])

    [<Fact>]
    let ``the most recent career is used`` () =
        Assert.Equal(Some "Officer", CareerRules.lastPrimary (bauhaus [ "Soldier"; "Officer" ]) [])

    [<Fact>]
    let ``unemployment is skipped when passed`` () =
        Assert.Equal(Some "Soldier", CareerRules.lastPrimary (bauhaus [ "Soldier"; "Unemployed" ]) [ "Unemployed" ])

    [<Fact>]
    let ``the iconic career is always skipped`` () =
        let c = characterWith [ "Soldier"; "Bone Hussar" ] "Bauhaus" (Some "Bone Hussar")
        Assert.Equal(Some "Soldier", CareerRules.lastPrimary c [])

    [<Fact>]
    let ``a faction supplies its own skipped names`` () =
        let c = bauhaus [ "Soldier"; "Pilgrim" ]
        Assert.Equal(Some "Pilgrim", CareerRules.lastPrimary c [])
        Assert.Equal(Some "Soldier", CareerRules.lastPrimary c [ "Pilgrim" ])

    [<Fact>]
    let ``a history of nothing but skipped names is nothing`` () =
        Assert.Equal(None, CareerRules.lastPrimary (bauhaus [ "Unemployed"; "Unemployed" ]) [ "Unemployed" ])

    [<Fact>]
    let ``an iconic career alone is nothing`` () =
        let c = characterWith [ "Bone Hussar" ] "Bauhaus" (Some "Bone Hussar")
        Assert.Equal(None, CareerRules.lastPrimary c [])

    [<Fact>]
    let ``a repeated career reads as itself`` () =
        let c = bauhaus [ "Soldier"; "Unemployed"; "Soldier" ]
        Assert.Equal(Some "Soldier", CareerRules.lastPrimary c [ "Unemployed" ])

    // ------------------------------------------------------------------
    // BauhausEmployment
    // ------------------------------------------------------------------

    /// The first Bauhaus Unemployment Table variant name.
    let private unemploymentVariant () : string =
        let variants = Tables.unemploymentBauhaus().["variants"].AsObject()
        CareerTables.variantKeys variants |> List.head

    [<Fact>]
    let ``the bauhaus unemployment entries are skipped`` () =
        let variant = unemploymentVariant ()
        let c = bauhaus [ "Soldier"; variant ]
        Assert.Equal(Some "Soldier", CareerRules.BauhausEmployment.prevCareer c)

    [<Fact>]
    let ``a pilgrim year is skipped`` () =
        let c = bauhaus [ "Soldier"; "Pilgrim" ]
        Assert.Equal(Some "Soldier", CareerRules.BauhausEmployment.prevCareer c)

    [<Fact>]
    let ``a character with no history is not locked`` () =
        let c = bauhaus []
        Assert.Equal(None, CareerRules.BauhausEmployment.prevCareer c)
        Assert.False(CareerRules.BauhausEmployment.locked c)

    [<Fact>]
    let ``another faction is never locked`` () =
        let c = characterWith [ "Soldier" ] "Capitol" None
        Assert.False(CareerRules.BauhausEmployment.locked c)

    [<Fact>]
    let ``a bauhauser is locked to his career`` () =
        Assert.True(CareerRules.BauhausEmployment.locked (bauhaus [ "Soldier" ]))

    [<Fact>]
    let ``a fired career does not lock`` () =
        let c = bauhaus [ "Soldier" ]
        let c' = { c with bauhaus = { c.bauhaus with firedCareers = [ "Soldier" ] } }
        Assert.False(CareerRules.BauhausEmployment.locked c')

    [<Fact>]
    let ``rejecting a locked character uses the lifelong message`` () =
        let ex =
            TestHelpers.throwsDecision (fun () ->
                CareerRules.BauhausEmployment.rejectIfLocked (bauhaus [ "Soldier" ]))
        Assert.Equal(CareerRules.LIFELONG_EMPLOYMENT_ERROR, ex.Message)

    [<Fact>]
    let ``an unlocked character passes the check`` () =
        CareerRules.BauhausEmployment.rejectIfLocked (characterWith [ "Soldier" ] "Capitol" None)

    [<Fact>]
    let ``any unemployment in the history is reported`` () =
        Assert.False(CareerRules.BauhausEmployment.hadUnemployment (bauhaus [ "Soldier" ]))
        Assert.True(CareerRules.BauhausEmployment.hadUnemployment (bauhaus [ "Soldier"; "Unemployed" ]))
        Assert.True(CareerRules.BauhausEmployment.hadUnemployment (bauhaus [ "Soldier"; unemploymentVariant () ]))
