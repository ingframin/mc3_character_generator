namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Decision 5: Education — Whitestar variant (faction source book).
///
/// Port of d5_whitestar_education.py. The core education table under the State
/// Sponsored Whitestar Education Program. A character with an Earnings Rating
/// of one or more may take Ranged Weapons as an education Elective Skill to
/// join the Stronghold Defence Volunteer Cadre, or Command or Ranged Weapons
/// as one of Those Who Govern. A character reduced to an Earnings Rating of
/// zero may freely choose the Nameless Iconic Career. The Whitestar Adolescent
/// Event Table applies via the character's event faction (routed by the shared
/// withEventsCore).
/// </summary>
module D5WhitestarEducation =

    /// The Stronghold Defence Volunteer Cadre.
    let private sdvcName = "Stronghold Defence Volunteer Cadre"

    let prompt =
        "Roll 1d6 on Column A of the Education Table. One Life point " +
        "picks (or rolls) from Column A or B; two Life points pick (or " +
        "roll) from Column C. An Earnings Rating of one or more lets " +
        "you join the Stronghold Defence Volunteer Cadre by taking its " +
        "skill as an elective. Afterwards roll 2d20 on the Whitestar " +
        "Adolescent Event Table (one Life point re-rolls)."

    /// The Cadre skills this education may still offer as an elective.
    let private sdvcSkills (c: Character) (result: JsonObject option) : string list =
        match result with
        | None -> []
        | Some res ->
            if c.earningsRating < 1 then
                []
            else
                let block = D5Education.resultData res
                let provided =
                    Set.ofList (Tables.getStringList "mandatory skills" block
                                @ Tables.getStringList "elective skills" block)
                let wanted =
                    if c.socialStatus = Some "Those Who Govern" then
                        [ "Ranged Weapons"; "Command" ]
                    else
                        [ "Ranged Weapons" ]
                wanted |> List.filter (fun s -> not (Set.contains s provided))

    /// The core specs with the Cadre skills folded into the elective menu.
    let private whitestarChoiceSpecs (c: Character) (result: JsonObject option) : ChoiceSpec list =
        let specs = D5Education.coreChoiceSpecs c result
        let sdvc = sdvcSkills c result
        if List.isEmpty sdvc then
            specs
        else
            specs
            |> List.map (fun spec ->
                if spec.name = "elective_skills" then
                    let sdvcText = String.concat " or " sdvc
                    { spec with
                        options = spec.options @ sdvc
                        label = $"{spec.label} ({sdvcText} also joins the {sdvcName})" }
                else
                    spec)

    /// Joining the Cadre is taking its skill as one of the electives. Reads the
    /// Earnings Rating after the core apply (the adolescent event may have
    /// changed it), as the Python original did.
    let private applySdvc (c: Character) (input: DecisionInput) : Character =
        if c.earningsRating < 1 then
            c
        else
            let chosen =
                match Map.tryFind "elective_skills" input.choices with
                | Some (:? JsonArray as arr) ->
                    arr
                    |> Seq.choose (fun item ->
                        match item with
                        | :? JsonValue as v ->
                            match v.TryGetValue<string>() with
                            | true, s -> Some s
                            | false, _ -> None
                        | _ -> None)
                    |> Seq.toList
                | Some (:? JsonValue as v) ->
                    match v.TryGetValue<string>() with
                    | true, s -> [ s ]
                    | false, _ -> []
                | _ -> []
            let result =
                input.result
                |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
            let block = D5Education.resultData result
            let provided =
                Set.ofList (Tables.getStringList "mandatory skills" block
                            @ Tables.getStringList "elective skills" block)
            let skill =
                [ "Ranged Weapons"; "Command" ]
                |> List.tryFind (fun s -> List.contains s chosen && not (Set.contains s provided))
            match skill with
            | None -> c
            | Some skill ->
                let c = { c with whitestar = { c.whitestar with sdvcSkill = Some skill } }
                let c =
                    (c, [ "Zhivotnoye infantry weapon"
                          "combat helmet"
                          "bullet-proof vest"
                          "light military shoulder pads" ])
                    ||> List.fold (fun c item -> Character.addEquipment item c)
                let officer =
                    if skill = "Command" then ", may be exchanged for an Ironhand Autopistol"
                    else ""
                Character.log
                    $"{sdvcName} ({skill}): the kit stays locked in a cabinet at home unless you are training or called up{officer}; every use must be reported"
                    c

    /// Earnings Rating zero: the Nameless Iconic Career is open.
    let private applyNamelessRule (c: Character) : Character =
        if c.earningsRating > 0 then
            c
        else
            let c = { c with whitestar = { c.whitestar with nameless = true } }
            Character.log
                "State Sponsored Whitestar Education Program: reduced to an Earnings Rating of zero, you may freely choose the Nameless Iconic Career, regardless of prerequisites"
                c

    /// Apply: the core apply, then the Cadre joining and the Nameless rule.
    let private apply (c: Character) (input: DecisionInput) : Character =
        let c = D5Education.applyCore whitestarChoiceSpecs input.result D5Education.title c input
        let c = applySdvc c input
        applyNamelessRule c

    /// Decision 5 on the core Education Table under the Whitestar program.
    let decision : Decision =
        { Decision.baseDecision "d5" D5Education.title prompt with
            pendingPrompt = D5Education.pendingPrompt
            canRoll = true
            options = Some D5Education.coreOptions
            rerolls = Some D5Education.coreRerolls
            extraActions = Some D5Education.coreExtraActions
            choices = Some (fun ctx -> whitestarChoiceSpecs ctx.character ctx.state.result)
            pendingPick = Some D5Education.pendingPickCore
            pendingOptions = Some D5Education.pendingOptionsCore
            roll = Some D5Education.coreRoll
            rollTarget = Some D5Education.coreRollTarget
            pick = Some D5Education.corePick
            pickPending = Some D5Education.pickPendingCore
            reroll = Some D5Education.coreReroll
            runExtra = Some D5Education.coreRunExtra
            apply = apply }
