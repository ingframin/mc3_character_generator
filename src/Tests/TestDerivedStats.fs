namespace MC3.Tests

open Xunit
open MC3.Engine

/// <summary>
/// The sheet-time derived statistics (port of test_derived_stats.py).
/// derive() is the only place the sheet's damage bonuses, wound track,
/// Influence and asset total are computed; the faction modifiers are applied
/// here and the wound track may never go below zero.
/// </summary>
module TestDerivedStats =

    /// A character with the given attributes overridden (the rest stay at 5).
    let private characterWith (attrs: (string * int) list) : Character =
        let c = Character.defaultCharacter
        (c, attrs)
        ||> List.fold (fun c (n, v) -> { c with attributes = Map.add n v c.attributes })

    [<Fact>]
    let ``the wound track has every row`` () =
        let derived = DerivedStats.derive Character.defaultCharacter
        Assert.Equal<Set<string>>(Set.ofList DerivedStats.woundRows, Set.ofSeq (derived.wounds |> Map.toList |> List.map fst))

    [<Fact>]
    let ``damage bonuses follow their attribute`` () =
        let c = characterWith [ "Awareness", 8; "Strength", 4; "Personality", 6 ]
        let derived = DerivedStats.derive c
        Assert.Equal(Tables.damageBonusFor 8, derived.rangedBonus)
        Assert.Equal(Tables.damageBonusFor 4, derived.closeCombatBonus)
        Assert.Equal(Tables.damageBonusFor 6, derived.influence)

    [<Fact>]
    let ``a better attribute never lowers a damage bonus`` () =
        let low = (DerivedStats.derive (characterWith [ "Strength", 2 ])).closeCombatBonus
        let high = (DerivedStats.derive (characterWith [ "Strength", 10 ])).closeCombatBonus
        Assert.True(high >= low)

    [<Fact>]
    let ``wounds come from physique plus strength`` () =
        let c = characterWith [ "Physique", 5; "Strength", 6 ]
        let expected = Tables.woundsFor 11
        let derived = DerivedStats.derive c
        for row in DerivedStats.woundRows do
            Assert.Equal(Tables.getInt row expected, derived.wounds.[row])

    [<Fact>]
    let ``the mishima row shift moves the wound lookup`` () =
        let c = characterWith [ "Physique", 5; "Strength", 6 ]
        let c = { c with mishima = { c.mishima with woundsRowShift = 2 } }
        let expected = Tables.woundsFor 13
        let derived = DerivedStats.derive c
        for row in DerivedStats.woundRows do
            Assert.Equal(Tables.getInt row expected, derived.wounds.[row])

    [<Fact>]
    let ``capitol wound deltas are added per row`` () =
        let c = characterWith [ "Physique", 5; "Strength", 6 ]
        let baseline = (DerivedStats.derive c).wounds
        let c = Character.shiftWounds "torso" 2 c
        let derived = DerivedStats.derive c
        Assert.Equal(baseline.["torso"] + 2, derived.wounds.["torso"])
        Assert.Equal(baseline.["head"], derived.wounds.["head"])

    [<Fact>]
    let ``a wound row never goes below zero`` () =
        let mutable c = characterWith [ "Physique", 1; "Strength", 1 ]
        for row in DerivedStats.woundRows do
            c <- Character.shiftWounds row -99 c
        let derived = DerivedStats.derive c
        for row in DerivedStats.woundRows do
            Assert.Equal(0, derived.wounds.[row])

    [<Fact>]
    let ``mental wounds are the attribute plus the mishima bonus`` () =
        let c = characterWith [ "Mental Strength", 7 ]
        Assert.Equal(7, (DerivedStats.derive c).mentalWounds)
        let c = { c with mishima = { c.mishima with bonusMentalWounds = 2 } }
        Assert.Equal(9, (DerivedStats.derive c).mentalWounds)

    [<Fact>]
    let ``assets are personality plus the asset notes`` () =
        let c = characterWith [ "Personality", 6 ]
        Assert.Equal(6, (DerivedStats.derive c).assets)
        let c = Character.addAssets "a flat" c |> Character.addAssets "a car"
        Assert.Equal(8, (DerivedStats.derive c).assets)

    [<Fact>]
    let ``fame and the criminal record come from the capitol state`` () =
        let c = Character.defaultCharacter
        let c = Character.addFame 3 c
        let c = Character.gainCriminalRecord c
        let derived = DerivedStats.derive c
        Assert.Equal(0, derived.fame) // the record wiped it
        Assert.True(derived.criminalRecord)

    [<Fact>]
    let ``the corruption soak delta is passed through`` () =
        let c = Character.defaultCharacter
        let c = { c with capitol = { c.capitol with corruptionSoakDelta = -2 } }
        Assert.Equal(-2, (DerivedStats.derive c).corruptionSoakDelta)

    [<Fact>]
    let ``deriving does not change the character`` () =
        let c = characterWith [ "Strength", 5 ]
        let before = c
        DerivedStats.derive c |> ignore
        Assert.Equal(before, c)

    [<Fact>]
    let ``deriving twice gives the same sheet`` () =
        let c = characterWith [ "Physique", 6; "Strength", 6; "Awareness", 5 ]
        let c = Character.shiftWounds "legs" 1 c
        let c = { c with mishima = { c.mishima with bonusMentalWounds = 1 } }
        Assert.Equal(DerivedStats.derive c, DerivedStats.derive c)
