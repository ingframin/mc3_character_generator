namespace MC3.Engine.Decisions

open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Applying a rolled primary career to the character. (Port of career_apply.py.)
///
/// Applies a decision result (plus the player's choices) to the character,
/// stage by stage: row resolution, attribute bonuses, skills, talents and
/// signatures, the career record, and the event outcomes. Every stage is a
/// pure Character -&gt; Character transformation, threaded through in the
/// Python original's order so the journal reads the same.
/// </summary>
module CareerApply =

    /// The string of a single-choice answer (Python's choice_value returns the
    /// raw value; these specs are all selects, so it is a string).
    let private answerText (answer: ChoiceAnswer) : string =
        match answer with
        | ChoiceAnswer.Text s -> s
        | ChoiceAnswer.Number n -> string n
        | ChoiceAnswer.Multi vals -> String.concat "," vals

    /// The single string answer to a spec, when present and non-empty
    /// (Python's choices.get(name) used with `or` / compared to a string).
    let private choiceText (choices: ChoiceMap) (name: string) : string option =
        match Map.tryFind name choices with
        | Some (ChoiceAnswer.Text s) when not (System.String.IsNullOrEmpty s) -> Some s
        | _ -> None

    /// A choice spec by name; a DecisionError instead of KeyError if the
    /// character state drifted between rendering and applying.
    let private spec (specs: Map<string, ChoiceSpec>) (name: string) : ChoiceSpec =
        match Map.tryFind name specs with
        | Some s -> s
        | None -> decisionError $"Choices for {name} are not available; re-roll the career"

    /// Set a stored skill's Signature flag (Python's
    /// character.skill(name).signature = value mutates the stored Skill; an
    /// untrained skill is transient, so setting it changes nothing).
    let private setSignature (name: string) (value: bool) (c: Character) : Character =
        match Map.tryFind name c.skills with
        | Some s -> { c with skills = Map.add name { s with signature = value } c.skills }
        | None -> c

    // ------------------------------------------------------------------
    // Row resolution: the sub-career / unemployment variant swap
    // ------------------------------------------------------------------

    /// Swap the rolled career row for the chosen sub-career or unemployment
    /// variant block, validating the choice. Returns the row and the variant
    /// name (None when the rolled row stands).
    let private resolveRow (character: Character) (result: JsonObject) (choices: ChoiceMap) : JsonObject * string option =
        let mutable row = CareerTables.getObject "data" result
        let mutable variant = None
        match CareerTables.tryGetObject "sub_variants" result with
        | Some variants when variants.Count > 0 ->
            let chosen =
                match choiceText choices "sub_career" with
                | Some s -> s
                | None -> CareerTables.tryGetString "sub_name" result |> Option.defaultValue ""
            match variants.[chosen] with
            | null -> decisionError $"Invalid sub-career: {chosen}"
            | blockNode ->
                let block =
                    match blockNode with
                    | :? JsonValue as v ->
                        match v.TryGetValue<string>() with
                        | true, "core" ->
                            let _, coreRow =
                                CareerTables.careerRow (Tables.getString "career" result) character.faction
                            coreRow
                        | _ -> decisionError $"Invalid sub-career: {chosen}"
                    | :? JsonObject as o -> o
                    | _ -> decisionError $"Invalid sub-career: {chosen}"
                row <- CareerTables.copyWithCareer block (Tables.getString "career" result)
                variant <- Some chosen
        | _ -> ()
        match CareerTables.tryGetObject "unemployment_variants" result with
        | Some variants when variants.Count > 0 ->
            let chosen =
                match choiceText choices "unemployed_career" with
                | Some s -> s
                | None -> CareerTables.tryGetString "unemployment" result |> Option.defaultValue ""
            match variants.[chosen] with
            | null -> decisionError $"Invalid unemployment career: {chosen}"
            | :? JsonObject as block ->
                let barredEdu = Tables.getStringList "barred_education" block
                let barredCar = Tables.getStringList "barred_careers" block
                let eduBarred =
                    character.education |> Option.exists (fun e -> List.contains e barredEdu)
                let careerBarred =
                    character.careers
                    |> List.exists (fun c ->
                        barredCar |> List.exists (fun b -> c = b || c.StartsWith(b)))
                if eduBarred || careerBarred then
                    let restriction = Tables.getString "restriction" block
                    decisionError $"Entry restriction for {chosen}: {restriction}"
                row <- CareerTables.copyWithCareer block chosen
                variant <- Some chosen
            | _ -> decisionError $"Invalid unemployment career: {chosen}"
        | _ -> ()
        row, variant

    // ------------------------------------------------------------------
    // The apply stages
    // ------------------------------------------------------------------

    /// Attribute bonuses apply to the first career only.
    let private applyAttributeBonuses (character: Character) (row: JsonObject) : Character =
        if not (List.isEmpty character.careers) then
            character
        else
            let attribs = CareerTables.getObject "attribs" row
            (character, attribs)
            ||> Seq.fold (fun c kvp ->
                let bonus =
                    match kvp.Value with
                    | :? JsonValue as v ->
                        match v.TryGetValue<int>() with
                        | true, i -> i
                        | false, _ -> 0
                    | _ -> 0
                if bonus <> 0 then Character.raiseAttribute kvp.Key bonus c
                else c)

    let private applySkills (character: Character) (row: JsonObject) (choices: ChoiceMap) (specs: Map<string, ChoiceSpec>) : Character =
        let mutable mandatory = CareerTables.rowSkills row "mandatory skills"
        let elective =
            if Tables.getString "career" row = "Unemployed" then
                let otherSkill =
                    Choices.choiceValue choices "other_skill" (Some (spec specs "other_skill"))
                mandatory <- mandatory @ [ answerText otherSkill ]
                [ answerText (Choices.choiceValue choices "elective_skills" (Some (spec specs "elective_skills"))) ]
            else
                Choices.multiValues choices (spec specs "elective_skills") true
        (character, mandatory @ elective)
        ||> List.fold (fun c skill ->
            let _, c' = Character.trainSkill skill 1 "E" c
            c')

    let private applyTalentsAndSignatures (character: Character) (choices: ChoiceMap) (specs: Map<string, ChoiceSpec>) : Character =
        let c1 =
            match Map.tryFind "talent" specs with
            | Some talentSpec when not (List.isEmpty talentSpec.options) ->
                let answer = Choices.choiceValue choices "talent" (Some talentSpec)
                Talents.gain character (answerText answer)
            | _ -> character
        let c2 =
            match Map.tryFind "signature_skill" specs with
            | Some sigSpec ->
                let answer = Choices.choiceValue choices "signature_skill" (Some sigSpec)
                Character.nominateSignature (answerText answer) c1
            | None -> c1
        match Map.tryFind "sig_replace_old" specs with
        | Some oldSpec ->
            let oldName = answerText (Choices.choiceValue choices "sig_replace_old" (Some oldSpec))
            let newSpec = spec specs "sig_replace_new"
            let newName = answerText (Choices.choiceValue choices "sig_replace_new" (Some newSpec))
            let promotions = c2.bauhaus.promotions - 2
            let c3 = { c2 with bauhaus = { c2.bauhaus with promotions = promotions } }
            let c4 = setSignature oldName false c3
            let c5 = setSignature newName true c4
            let _, c6 = Character.trainSkill newName 1 "E" c5
            Character.log $"Spent 2 Promotions: Signature Skill {oldName} replaced by {newName} (now {promotions})" c6
        | None -> c2

    let private regainLpIfUnemployed (character: Character) : Character =
        let phases = character.unemployedPhases + 1
        let c1 = { character with unemployedPhases = phases }
        if phases <= 2 then
            Character.log "Unemployed: regained one Life point" { c1 with lifePoints = c1.lifePoints + 1 }
        else
            c1

    /// Record the career: earnings, equipment, age, unemployment phases,
    /// career history and its log entries, dishonoured re-entry.
    let private applyCareerRecord (character: Character) (result: JsonObject) (row: JsonObject) (variant: string option) : Character =
        let earnings = CareerTables.tryGetInt "earnings" row |> Option.defaultValue 0
        let c1 = Character.earningsFloor earnings character
        let c2 =
            match row.["equipment"] with
            | :? JsonValue as v ->
                match v.TryGetValue<string>() with
                | true, s -> Character.addEquipment s c1
                | false, _ -> c1
            | :? JsonArray as arr ->
                (c1, arr)
                ||> Seq.fold (fun c item ->
                    match item with
                    | :? JsonValue as v ->
                        match v.TryGetValue<string>() with
                        | true, s -> Character.addEquipment s c
                        | false, _ -> c
                    | _ -> c)
            | _ -> c1
        let ageYears =
            match CareerTables.tryGetInt "age_years" result with
            | Some years -> years
            | None -> decisionError "Missing age_years in career result"
        let c3 = { c2 with age = c2.age + ageYears }
        let career = Tables.getString "career" row
        let c4 = if career = "Unemployed" then regainLpIfUnemployed c3 else c3
        let isFree = CareerTables.flag "free" result
        let c5 =
            if isFree then Character.log $"Used free career option from education: {career}" c4
            else c4
        let c6 = { c5 with careers = c5.careers @ [ career ] }
        let column = CareerTables.tryGetString "column" result |> Option.defaultValue ""
        let rollText =
            result.["roll"] |> Option.ofObj
            |> Option.map CareerTables.pyNodeText |> Option.defaultValue "None"
        let c7 = Character.log $"Career: {career} for {ageYears} years (Column {column}, roll {rollText})" c6
        let c8 =
            match variant with
            | Some v -> Character.log $"Career variant: {v}" c7
            | None -> c7
        if List.contains career character.mishima.dishonouredCareers && not isFree then
            let c9 = Character.adjustEarnings -1 None c8
            Character.log $"Dishonoured re-entry into {career}: -1 Earnings Rating" c9
        else
            c8

    let private applyEventOutcomes (character: Character) (result: JsonObject) (row: JsonObject) (choices: ChoiceMap) : Character =
        let mech =
            CareerTables.tryGetObject "event_mech" result |> Option.defaultValue (JsonObject())
        let career = Tables.getString "career" row
        let c1 = EventMech.applyPersecution character result "persecution_roll"
        let c2 = EventMech.applyEventMech c1 mech
        let c3 =
            match CareerTables.tryGetInt "variant_fame" result with
            | Some fame when fame <> 0 -> Character.addFame fame c2
            | _ -> c2
        let c4 =
            if character.faction = Some "Capitol" && career.StartsWith("Military") then
                let ageYears = CareerTables.tryGetInt "age_years" result |> Option.defaultValue 0
                Character.addMilitaryYears ageYears c3
            else
                c3
        let c5 =
            if CareerTables.flag "trial_choice" mech then
                match choiceText choices "trial_outcome" with
                | Some "win" ->
                    let c = Character.adjustEarnings -1 None c4
                    Character.log "Won the trial: -1 Earnings Rating; owe four assets in legal fees" c
                | Some "lose" -> Character.gainCriminalRecord c4
                | _ -> decisionError "Choose the trial outcome (win or lose)"
            else
                c4
        let c6 =
            if CareerTables.flag "continue" result then
                let promotions = c5.bauhaus.promotions + 1
                let c = { c5 with bauhaus = { c5.bauhaus with promotions = promotions } }
                Character.log $"Continued {career}: gained one Promotion (now {promotions})" c
            else
                c5
        let c7 =
            if CareerTables.flag "unemployment" result then
                let c = regainLpIfUnemployed c6
                match CareerTables.tryGetInt "promotion" row with
                | Some p when p <> 0 ->
                    let promotions = c.bauhaus.promotions + p
                    let c' = { c with bauhaus = { c.bauhaus with promotions = promotions } }
                    Character.log $"Gained {p} Promotion(s) from {career}" c'
                | _ -> c
            else
                c6
        let c8 =
            if CareerTables.flag "choice26" mech then
                match choiceText choices "choice26" with
                | Some "Reduce Serious Wounds by one" -> Character.shiftWounds "serious" -1 c7
                | Some "Gain an enemy in a random corporation" ->
                    Character.log "Gained an enemy in a random corporation" c7
                | Some "Reduce Mental Wounds by one" ->
                    { c7 with mishima = { c7.mishima with bonusMentalWounds = c7.mishima.bonusMentalWounds - 1 } }
                | _ -> decisionError "Choose one effect for the Reserve duty event"
            else
                c7
        let eventRoll = CareerTables.tryGetInt "event_roll" result |> Option.defaultValue 0
        let eventText = CareerTables.tryGetString "event" result |> Option.defaultValue ""
        let effectsText = CareerTables.tryGetString "event_effects" result |> Option.defaultValue ""
        let c9 = Character.log $"Career event ({eventRoll}): {eventText}. {effectsText}" c8
        Character.recordCareerEvent eventText c9

    // ------------------------------------------------------------------
    // The whole application, stage by stage
    // ------------------------------------------------------------------

    let apply (character: Character) (result: JsonObject) (choices: ChoiceMap) (specs: Map<string, ChoiceSpec>) : Character =
        let row, variant = resolveRow character result choices
        let c1, row = CareerCartel.adopt character result row choices
        let c2, row = CareerLuna.adopt c1 result row choices
        let c3 = applyAttributeBonuses c2 row
        let c4 = applySkills c3 row choices specs
        let c5 = applyTalentsAndSignatures c4 choices specs
        let c6 = applyCareerRecord c5 result row variant
        applyEventOutcomes c6 result row choices
