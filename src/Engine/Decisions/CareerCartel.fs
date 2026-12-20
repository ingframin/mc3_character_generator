namespace MC3.Engine.Decisions

open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// The Cartel's career replacements (Cartel source book, p. 14, as corrected
/// by the errata: Cartel Investigator for Police, Consultant and Lobbyist for
/// Corporate Executive, Bodyguard for Military). (Port of career_cartel.py.)
///
/// The Cartel offers four careers in place of core ones: a character who rolls
/// or picks a replaced career may take a Cartel career instead of it. Taking
/// one is how a character joins the Cartel, so it sets the Cartel affiliation.
///
/// Each replacement is a potential swap for the rolled career, so the rolled
/// row stays in the result until the player's choice is applied.
/// </summary>
module CareerCartel =

    /// The affiliation a character takes on with a Cartel career.
    let AFFILIATION = "Cartel"

    /// Rolled core career -> the list of Cartel careers that may replace it.
    let private table () : JsonObject = Tables.careerVariantsCartel ()

    /// The Cartel entries of a career result, when it has any.
    let replacements (result: JsonObject option) : JsonObject list =
        match result with
        | None -> []
        | Some res ->
            let offered =
                match res.["cartel_variant"] with
                | :? JsonArray as arr -> arr.Count > 0
                | _ -> false
            if not offered then []
            else
                match table().[Tables.getString "career" res] with
                | :? JsonArray as arr ->
                    arr
                    |> Seq.choose (fun item ->
                        match item with
                        | :? JsonObject as o -> Some o
                        | _ -> None)
                    |> Seq.toList
                | _ -> []

    /// Offer the replacement on a rolled career. The swap is the player's
    /// decision, so the rolled row stays in the result until applied.
    let offer (resolved: JsonObject) : unit =
        match table().[Tables.getString "career" resolved] with
        | :? JsonArray as arr when arr.Count > 0 ->
            let names = JsonArray()
            for item in arr do
                match item with
                | :? JsonObject as e -> names.Add(JsonBuild.strNode (Tables.getString "career" e))
                | _ -> ()
            resolved.["cartel_variant"] <- names
        | _ -> ()

    /// The choice between the rolled career and its Cartel replacements.
    let choiceSpecs (result: JsonObject option) : ChoiceSpec list =
        let entries = replacements result
        if List.isEmpty entries then []
        else
            let res = result.Value
            let career = Tables.getString "career" res
            let names = entries |> List.map (fun e -> Tables.getString "career" e)
            let joined = String.concat " or " names
            [{ Choices.defaultSpec with
                name = "cartel_career"
                label = $"Cartel replacement: {joined} in place of {career} (taking one joins the Cartel)"
                kind = ChoiceKind.Select
                count = Some 1
                options = career :: names }]

    /// The replacements' `key` skills, so both careers' are offered.
    let skills (result: JsonObject option) (key: string) : string list =
        ([], replacements result)
        ||> List.fold (fun acc entry ->
            match entry.["block"] with
            | :? JsonObject as block ->
                (acc, CareerTables.rowSkills block key)
                ||> List.fold (fun acc' s ->
                    if List.contains s acc' then acc' else acc' @ [ s ])
            | _ -> acc)

    /// A later career phase continuing a Cartel career.
    ///
    /// The Continue option names the previous career, which is not in the
    /// birth faction's career tables: the slot the Cartel career replaced
    /// provides the column and roll.
    let continuation (character: Character) (optionId: string) : JsonObject option =
        if not (optionId.StartsWith("continue|")) then None
        else
            let name = optionId.Substring("continue|".Length)
            table()
            |> Seq.tryPick (fun kvp ->
                match kvp.Value with
                | :? JsonArray as entries ->
                    entries
                    |> Seq.tryPick (fun item ->
                        match item with
                        | :? JsonObject as e when Tables.getString "career" e = name ->
                            let column, row = CareerTables.careerRow kvp.Key character.faction
                            let result = JsonObject()
                            result.["column"] <- JsonBuild.strNode column
                            result.["roll"] <-
                                row.["roll"] |> Option.ofObj
                                |> Option.map (fun n -> n.DeepClone()) |> Option.toObj
                            result.["career"] <- JsonBuild.strNode name
                            result.["data"] <-
                                match e.["block"] with
                                | :? JsonObject as block -> CareerTables.copyWithCareer block name
                                | _ -> JsonObject()
                            result.["continue"] <- JsonBuild.boolNode true
                            Some result
                        | _ -> None)
                | _ -> None)

    /// The career row to apply: the Cartel block if the player takes it.
    ///
    /// Both careers are offered on one form, so the elective and talent
    /// choices may name either one; the adopted career decides what is
    /// trained. Taking the Cartel career sets the Cartel affiliation.
    /// Returns the new character and the row to apply (pure).
    let adopt (character: Character) (result: JsonObject) (row: JsonObject) (choices: ChoiceMap) : Character * JsonObject =
        let entries = replacements (Some result)
        if List.isEmpty entries then
            character, row
        else
            let career = Tables.getString "career" result
            let chosen =
                match Map.tryFind "cartel_career" choices with
                | Some (ChoiceAnswer.Text s) when not (System.String.IsNullOrEmpty s) -> s
                | _ -> career
            let names = career :: (entries |> List.map (fun e -> Tables.getString "career" e))
            if not (List.contains chosen names) then
                decisionError $"Invalid Cartel career: {chosen}"
            if chosen = career then
                character, row
            else
                let entry = entries |> List.find (fun e -> Tables.getString "career" e = chosen)
                let bureau = Tables.getString "bureau" entry
                let c' = Character.adoptAffiliation AFFILIATION character
                let c'' = Character.log $"Cartel career: {chosen} in place of {career}, {bureau}" c'
                let adopted =
                    match entry.["block"] with
                    | :? JsonObject as block -> CareerTables.copyWithCareer block chosen
                    | _ -> JsonObject()
                c'', adopted
