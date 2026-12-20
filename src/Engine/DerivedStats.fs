namespace MC3.Engine

/// <summary>
/// Derived statistics computed from the finished character sheet (Decision 8).
///
/// `derive` is the only place the character sheet's damage bonuses, wound
/// track, Influence and asset total are computed. The faction modifiers
/// (Mishima's wound-row shift and Mental Wounds, Capitol's per-row wound
/// deltas) are applied here, and the wound track may never go below zero.
/// It is a pure read: deriving never changes the character.
/// </summary>
type DerivedStats = {
    rangedBonus: int
    closeCombatBonus: int
    influence: int
    mentalWounds: int
    wounds: Map<string, int>
    assets: int
    fame: int
    criminalRecord: bool
    corruptionSoakDelta: int
}

module DerivedStats =

    /// The wound tracks, in sheet order.
    let woundRows : string list = [ "head"; "torso"; "arms"; "legs"; "serious"; "critical" ]

    /// Damage bonuses, wounds, influence and asset total of a character.
    let derive (c: Character) : DerivedStats =
        let attr name = Character.attr name c
        let physiqueStrength = attr "Physique" + attr "Strength"
        let baseWounds = Tables.woundsFor (physiqueStrength + c.mishima.woundsRowShift)
        let capitol = c.capitol
        let woundAt row =
            let baseValue = Tables.getInt row baseWounds
            let delta = capitol.woundsDelta |> Map.tryFind row |> Option.defaultValue 0
            max 0 (baseValue + delta)
        {
            rangedBonus = Tables.damageBonusFor (attr "Awareness")
            closeCombatBonus = Tables.damageBonusFor (attr "Strength")
            influence = Tables.damageBonusFor (attr "Personality")
            mentalWounds = attr "Mental Strength" + c.mishima.bonusMentalWounds
            wounds = woundRows |> List.map (fun row -> row, woundAt row) |> Map.ofList
            assets = attr "Personality" + List.length c.assetNotes
            fame = capitol.fame
            criminalRecord = capitol.criminalRecord
            corruptionSoakDelta = capitol.corruptionSoakDelta
        }
