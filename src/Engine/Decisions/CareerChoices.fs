namespace MC3.Engine.Decisions

open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Choice specs shown to the player after a primary career is rolled.
/// (Port of career_choices.py.)
///
/// Builds the ChoiceSpec list for a rolled career result, in the Python
/// original's order. The Heretic's adjustments and the Brotherhood's Aspect
/// pick arrive through the CareerHooks hooks (ported separately).
/// </summary>
module CareerChoices =

    /// Convert the recorded choices (DecisionInput.choices, a
    /// Map&lt;string, JsonNode&gt;) to a ChoiceMap the Choices validators read.
    let choiceMapOf (choices: Map<string, JsonNode>) : ChoiceMap =
        choices
        |> Map.toList
        |> List.choose (fun (key, node) ->
            match node with
            | null -> None
            | :? JsonValue as v ->
                match v.TryGetValue<string>() with
                | true, s -> Some (key, ChoiceAnswer.Text s)
                | false, _ ->
                    match v.TryGetValue<int>() with
                    | true, i -> Some (key, ChoiceAnswer.Number i)
                    | false, _ -> None
            | :? JsonArray as arr ->
                let vals =
                    arr
                    |> Seq.choose (fun item ->
                        match item with
                        | :? JsonValue as v ->
                            match v.TryGetValue<string>() with
                            | true, s -> Some s
                            | false, _ -> None
                        | _ -> None)
                    |> Seq.toList
                Some (key, ChoiceAnswer.Multi vals)
            | _ -> None)
        |> Map.ofList

    /// The single string answer to a spec, when present and non-empty
    /// (Python's choices.get(name) used with `or`).
    let private choiceText (choices: ChoiceMap) (name: string) : string option =
        match Map.tryFind name choices with
        | Some (ChoiceAnswer.Text s) when not (System.String.IsNullOrEmpty s) -> Some s
        | _ -> None

    // ------------------------------------------------------------------
    // The spec builders, in the Python original's order
    // ------------------------------------------------------------------

    let private subCareerSpec (res: JsonObject) : ChoiceSpec list =
        match CareerTables.tryGetObject "sub_variants" res with
        | Some variants when variants.Count > 0 ->
            [{ Choices.defaultSpec with
                name = "sub_career"
                label = "Sub-career (pick one, or keep the roll)"
                kind = ChoiceKind.Select
                count = Some 1
                options = CareerTables.variantKeys variants }]
        | _ -> []

    let private trialOutcomeSpec (mech: JsonObject) : ChoiceSpec list =
        if CareerTables.flag "trial_choice" mech then
            [{ Choices.defaultSpec with
                name = "trial_outcome"
                label = "Trial outcome (event 18: Caught)"
                kind = ChoiceKind.Select
                count = Some 1
                options = [ "win"; "lose" ] }]
        else
            []

    /// Bauhaus Unemployment Table: the allowed careers (entry restrictions
    /// applied) plus the rolled career's elective skill.
    let private unemploymentSpecs (res: JsonObject) (character: Character) : ChoiceSpec list =
        match CareerTables.tryGetObject "unemployment_variants" res with
        | Some variants when variants.Count > 0 ->
            let allowed = ResizeArray<string>()
            for kvp in variants do
                let name = kvp.Key
                match kvp.Value with
                | :? JsonObject as block ->
                    let barredEdu = Tables.getStringList "barred_education" block
                    let barredCar = Tables.getStringList "barred_careers" block
                    let eduBarred =
                        character.education |> Option.exists (fun e -> List.contains e barredEdu)
                    let careerBarred =
                        character.careers
                        |> List.exists (fun c ->
                            barredCar |> List.exists (fun b -> c = b || c.StartsWith(b)))
                    // Thralls may not take the Student careers
                    let thrallStudent =
                        character.socialStatus = Some "Thrall" && name.StartsWith("Student")
                    if not eduBarred && not careerBarred && not thrallStudent then
                        allowed.Add(name)
                | _ -> allowed.Add(name)
            let unemployment =
                CareerTables.tryGetString "unemployment" res |> Option.defaultValue ""
            let allowedList =
                let current = List.ofSeq allowed
                if List.contains unemployment current then
                    unemployment :: (current |> List.filter (fun n -> n <> unemployment))
                else
                    current
            let block =
                match variants.[unemployment] with
                | :? JsonObject as o -> o
                | _ -> JsonObject()
            let options =
                if List.isEmpty allowedList then [ unemployment ] else allowedList
            [{ Choices.defaultSpec with
                name = "unemployed_career"
                label = "Unemployment (roll or choose)"
                kind = ChoiceKind.Select
                count = Some 1
                options = options }
             { Choices.defaultSpec with
                name = "elective_skills"
                label = "Elective skill: one of"
                kind = ChoiceKind.Select
                count = Some 1
                options = CareerTables.rowSkills block "elective skills" }]
        | _ -> []

    let private choice26Spec (mech: JsonObject) : ChoiceSpec list =
        if CareerTables.flag "choice26" mech then
            [{ Choices.defaultSpec with
                name = "choice26"
                label = "Reserve duty: choose one effect"
                kind = ChoiceKind.Select
                count = Some 1
                options = [ "Reduce Serious Wounds by one"
                            "Gain an enemy in a random corporation"
                            "Reduce Mental Wounds by one" ] }]
        else
            []

    let private electiveSpecs (res: JsonObject) (character: Character) (row: JsonObject) : ChoiceSpec list =
        let hasUnemployment =
            CareerTables.tryGetObject "unemployment_variants" res
            |> Option.exists (fun v -> v.Count > 0)
        if hasUnemployment then
            []
        elif Tables.getString "career" row = "Unemployed" then
            let allSkills = Tables.skillNames |> Set.toList |> List.sort
            [{ Choices.defaultSpec with
                name = "other_skill"
                label = "Unemployed: one other skill of your choice"
                kind = ChoiceKind.Select
                count = Some 1
                options = allSkills }
             { Choices.defaultSpec with
                name = "elective_skills"
                label = "Elective skill: one skill of your choice"
                kind = ChoiceKind.Select
                count = Some 1
                options = allSkills }]
        else
            let mutable electiveOptions = CareerTables.rowSkills row "elective skills"
            let hasSubVariants =
                CareerTables.tryGetObject "sub_variants" res
                |> Option.exists (fun v -> v.Count > 0)
            let officerRule =
                CareerTables.tryGetBool "officer_rule" res |> Option.defaultValue false
            if hasSubVariants && officerRule then
                let subName =
                    CareerTables.tryGetString "sub_name" res |> Option.defaultValue ""
                let block =
                    match CareerTables.tryGetObject "sub_variants" res with
                    | Some variants ->
                        match variants.[subName] with
                        | :? JsonObject as o -> Some o
                        | _ -> None
                    | None -> None
                match block with
                | Some b ->
                    let nobleOrOfficer =
                        Character.isNoble character || character.education = Some "Officer Training"
                    if CareerTables.flag "officer elective skills" b && nobleOrOfficer then
                        electiveOptions <- CareerTables.rowSkills b "officer elective skills"
                | None -> ()
            match character.bauhaus.reserves with
            | Some reserves ->
                if not (List.contains reserves electiveOptions)
                   && not (List.contains reserves (CareerTables.rowSkills row "mandatory skills")) then
                    electiveOptions <- electiveOptions @ [ reserves ]
            | None -> ()
            let cartel = CareerCartel.skills (Some res) "elective skills"
            electiveOptions <-
                electiveOptions @ (cartel |> List.filter (fun s -> not (List.contains s electiveOptions)))
            let luna = CareerLuna.skills (Some res) "elective skills"
            electiveOptions <-
                electiveOptions @ (luna |> List.filter (fun s -> not (List.contains s electiveOptions)))
            [{ Choices.defaultSpec with
                name = "elective_skills"
                label = "Elective skills: choose two"
                kind = ChoiceKind.Multi
                count = Some 2
                options = electiveOptions }]

    let private talentSpec (res: JsonObject) (character: Character) (row: JsonObject) : ChoiceSpec list =
        let mutable eligible =
            Choices.talentsFor character (CareerTables.rowSkills row "mandatory skills")
        let cartel =
            Choices.talentsFor character (CareerCartel.skills (Some res) "mandatory skills")
        eligible <- eligible @ (cartel |> List.filter (fun t -> not (List.contains t eligible)))
        let luna =
            Choices.talentsFor character (CareerLuna.skills (Some res) "mandatory skills")
        eligible <- eligible @ (luna |> List.filter (fun t -> not (List.contains t eligible)))
        if List.isEmpty eligible then
            []
        else
            [{ Choices.defaultSpec with
                name = "talent"
                label = "Select one talent"
                kind = ChoiceKind.Select
                count = Some 1
                options = eligible }]

    let private signatureSpecs (res: JsonObject) (phase: int) (character: Character) (row: JsonObject) : ChoiceSpec list =
        let trainable (s: string) =
            let sk = Character.skill s character
            sk.expertise >= 1 && not sk.signature
        if List.length character.careers < 2 then
            // no signature benefit on the 3rd/4th career
            let mutable sigOptions =
                CareerTables.rowSkills row "signature skill" |> List.filter trainable
            let cartel =
                CareerCartel.skills (Some res) "signature skill"
                |> List.filter (fun s -> not (List.contains s sigOptions) && trainable s)
            sigOptions <- sigOptions @ cartel
            let luna =
                CareerLuna.skills (Some res) "signature skill"
                |> List.filter (fun s -> not (List.contains s sigOptions) && trainable s)
            sigOptions <- sigOptions @ luna
            if not (List.isEmpty sigOptions)
               && List.length (Character.signatureSkills character) < Character.MAX_SIGNATURE_SKILLS then
                [{ Choices.defaultSpec with
                    name = "signature_skill"
                    label = "Signature Skill (gains an additional rank)"
                    kind = ChoiceKind.Select
                    count = Some 1
                    options = sigOptions }]
            else
                []
        elif not (character.faction = Some "Bauhaus" && phase >= 3 && character.bauhaus.promotions >= 2) then
            []
        else
            // Bauhaus: on the 3rd/4th career phase, spend two Promotions to
            // replace an existing Signature Skill (< 4 ranks) with one of the
            // current career's Signature Skills.
            let replaceable =
                Character.signatureSkills character
                |> List.filter (fun s -> s.expertise + s.focus < 4)
                |> List.map (fun s -> s.name)
            let newOptions =
                CareerTables.rowSkills row "signature skill" |> List.filter trainable
            if List.isEmpty replaceable || List.isEmpty newOptions then
                []
            else
                [{ Choices.defaultSpec with
                    name = "sig_replace_old"
                    label = "Signature Skill to replace (spends 2 Promotions)"
                    kind = ChoiceKind.Select
                    count = Some 1
                    options = replaceable }
                 { Choices.defaultSpec with
                    name = "sig_replace_new"
                    label = "New Signature Skill (from this career)"
                    kind = ChoiceKind.Select
                    count = Some 1
                    options = newOptions }]

    // ------------------------------------------------------------------
    // The full spec list for a rolled career result
    // ------------------------------------------------------------------

    let forCharacter (result: JsonObject option) (phase: int) (character: Character) : ChoiceSpec list =
        match result with
        | None -> []
        | Some res ->
            let row = CareerTables.getObject "data" res
            let mech =
                CareerTables.tryGetObject "event_mech" res |> Option.defaultValue (JsonObject())
            let specs = [
                yield! subCareerSpec res
                yield! CareerCartel.choiceSpecs result
                yield! CareerLuna.choiceSpecs result
                yield! trialOutcomeSpec mech
                yield! unemploymentSpecs res character
                yield! choice26Spec mech
                yield! electiveSpecs res character row
                yield! talentSpec res character row
                yield! signatureSpecs res phase character row
            ]
            let specs =
                match CareerHooks.aspectChoiceSpec character with
                | Some aspectSpec -> specs @ [ aspectSpec ]
                | None -> specs
            CareerHooks.hereticChoiceSpecs character result specs
