namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Decision 3, Bauhaus variant (d3_bauhaus_social_status.py): its own 2d6
/// status table. Nobility / Great House / Electoral House characters belong to
/// a Noble House (d20 table per tier) whose attribute bonus and skill replace
/// the status's own. One Life point up to Great House, two for Electoral House.
///
/// The Python apply rebinds its local result/data (but not self.result) when a
/// house is chosen, so the core apply reads the house-modified row while
/// self.choices(character) still reads the original result. apply here mirrors
/// that with an effective row and an effective house name: the item spec is
/// built from the original result (the rolled house's items), the attribute
/// bonuses and skills from the chosen house, and the house extras from the
/// effective house name.
/// </summary>
module D3BauhausSocialStatus =

    let private faction = Some "Bauhaus"

    let private prompt =
        "Roll 2d6 on the Bauhaus Social Status Table. Nobility and Noble " +
        "House characters also roll d20 for their Noble House. One Life " +
        "point selects any result up to Noble: Great House; two Life points " +
        "select Noble: Electoral House."

    /// The "no house" choice offered for the Nobility status.
    let private standardBenefits = "(standard Nobility benefits)"

    /// The noble-house table tier of a status.
    let private nobleTiers : Map<string, string> =
        Map.ofList [
            "Nobility", "noble"
            "Noble: Great House", "greater"
            "Noble: Electoral House", "elector"
        ]

    let private housesOfTier (tier: string) : JsonObject list =
        match Tables.nobleHousesBauhaus().[tier] with
        | :? JsonArray as arr -> D3SocialStatus.toObjList arr
        | _ -> []

    let private findRowIn (rows: JsonObject list) (roll: int) : JsonObject option =
        rows |> List.tryFind (fun row -> Tables.coversRoll row roll)

    let private houseEntry (tier: string) (name: string) : JsonObject =
        housesOfTier tier
        |> List.tryFind (fun h -> Tables.getString "house" h = name)
        |> Option.defaultWith (fun () -> decisionError $"Unknown noble house: {name}")

    let private distinctPreserveOrder (items: string list) : string list =
        ([], items)
        ||> List.fold (fun acc item -> if List.contains item acc then acc else acc @ [ item ])

    /// Roll the d20 Noble House table of the result's status tier and add
    /// house_roll, house and house_options to the (fresh) result.
    let private rollHouse (rng: Random) (result: JsonObject) : JsonObject =
        let status = Tables.getString "status" result
        match Map.tryFind status nobleTiers with
        | None -> result
        | Some tier ->
            let houses = housesOfTier tier
            let hroll = Dice.d20 rng
            match findRowIn houses hroll with
            | None -> decisionError $"No noble house for roll {hroll}"
            | Some house ->
                result.["house_roll"] <- JsonBuild.intNode hroll
                result.["house"] <- JsonBuild.strNode (Tables.getString "house" house)
                result.["house_options"] <-
                    JsonBuild.strListNode (houses |> List.map (fun h -> Tables.getString "house" h))
                result

    let private optionsFor () : OptionItem list =
        D3SocialStatus.rows faction
        |> List.map (fun row ->
            let status = Tables.getString "status" row
            let earnings = Tables.getInt "earnings" row
            { id = status
              label = $"{status} (Earnings {earnings})"
              lp = if status = "Noble: Electoral House" then 2 else 1
              action = "pick"
              note = None })

    /// The choice specs of the result, as the Python choices() builds them:
    /// the noble-house pick (with "Choose One" expanded out and the standard
    /// benefits added for Nobility), the union of the tier's house skill and
    /// attribute options, and the item of interest (the rolled house's items
    /// when it has any, else the status row's).
    let private specsFor (result: JsonObject option) : ChoiceSpec list =
        match result with
        | None -> []
        | Some r ->
            let status = Tables.getString "status" r
            let specs = ResizeArray<ChoiceSpec>()
            let tier = Map.tryFind status nobleTiers
            let mutable rolledHouse : JsonObject option = None
            match tier with
            | Some t ->
                let houseOptions = Tables.getStringList "house_options" r
                if not (List.isEmpty houseOptions) then
                    let mutable options = houseOptions
                    if List.contains "Choose One" options then
                        let filtered = options |> List.filter (fun h -> h <> "Choose One")
                        if not (List.isEmpty filtered) then
                            options <- filtered
                    if status = "Nobility" then
                        options <- options @ [ standardBenefits ]
                    specs.Add(
                        { Choices.defaultSpec with
                            name = "noble_house"
                            label = "Noble House (roll or choose)"
                            kind = ChoiceKind.Select
                            count = Some 1
                            options = options })
                    let rolledName = Tables.getString "house" r
                    rolledHouse <-
                        housesOfTier t
                        |> List.tryFind (fun h -> Tables.getString "house" h = rolledName)
                    let allHouses = housesOfTier t
                    let skillOpts =
                        allHouses
                        |> List.collect (fun h -> Tables.getStringList "skill_options" h)
                        |> distinctPreserveOrder
                    let attrOpts =
                        allHouses
                        |> List.collect (fun h -> Tables.getStringList "attribs_options" h)
                        |> distinctPreserveOrder
                    if not (List.isEmpty skillOpts) then
                        specs.Add(
                            { Choices.defaultSpec with
                                name = "house_skill"
                                label = "House skill (from the chosen house)"
                                kind = ChoiceKind.Select
                                count = Some 1
                                options = skillOpts })
                    if not (List.isEmpty attrOpts) then
                        specs.Add(
                            { Choices.defaultSpec with
                                name = "house_attrs"
                                label = "House attribute bonuses (choose two)"
                                kind = ChoiceKind.Multi
                                count = Some 2
                                options = attrOpts })
            | None -> ()
            let statusItems =
                Tables.getStringList "Items of Interest" (D3SocialStatus.equipmentRow faction status)
            let itemOptions =
                match tier, rolledHouse with
                | Some _, Some h ->
                    let items = Tables.getStringList "items" h
                    if not (List.isEmpty items) then items else statusItems
                | _ -> statusItems
            specs.Add(
                { Choices.defaultSpec with
                    name = "item"
                    label = "Pick one item of interest"
                    kind = ChoiceKind.Select
                    count = Some 1
                    options = itemOptions })
            specs |> Seq.toList

    let private applyBauhaus (c: Character) (input: DecisionInput) : Character =
        let result =
            input.result
            |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
        let choiceMap = D3SocialStatus.toChoiceMap input.choices
        let status = Tables.getString "status" result
        let tier = Map.tryFind status nobleTiers
        let houseOptions = Tables.getStringList "house_options" result

        // The effective row and house name: what the Python local
        // result/data rebinding produces. self.result itself is never updated,
        // so the item spec below still reads the original result.
        let mutable effectiveRow = D3SocialStatus.asObj result.["data"]
        let mutable effectiveHouseName = Tables.getString "house" result
        match tier with
        | Some t when not (List.isEmpty houseOptions) ->
            // apply's noble_house spec keeps "Choose One" (unlike choices()).
            let nobleHouseOptions =
                houseOptions @ (if status = "Nobility" then [ standardBenefits ] else [])
            let chosen =
                D3SocialStatus.readChoice choiceMap "noble_house"
                    (Some { Choices.defaultSpec with name = "noble_house"; options = nobleHouseOptions })
            if chosen <> standardBenefits then
                let house = houseEntry t chosen
                let row = D3SocialStatus.cloneObj effectiveRow
                let attribs = Tables.getStringList "attribs" house
                let attribsOptions = Tables.getStringList "attribs_options" house
                if not (List.isEmpty attribs) then
                    row.["Attribute Bonus"] <- JsonBuild.strListNode attribs
                elif not (List.isEmpty attribsOptions) then
                    let attrSpec =
                        { Choices.defaultSpec with
                            name = "house_attrs"
                            label = "house_attrs"
                            kind = ChoiceKind.Multi
                            count = Some 2
                            options = attribsOptions }
                    row.["Attribute Bonus"] <- JsonBuild.strListNode (D3SocialStatus.readMulti choiceMap attrSpec)
                let skill = Tables.getString "skill" house
                let skillOptions = Tables.getStringList "skill_options" house
                if not (String.IsNullOrEmpty skill) then
                    row.["skills"] <- JsonBuild.strListNode [ skill ]
                elif not (List.isEmpty skillOptions) then
                    let chosenSkill =
                        D3SocialStatus.readChoice choiceMap "house_skill"
                            (Some { Choices.defaultSpec with name = "house_skill"; options = skillOptions })
                    row.["skills"] <- JsonBuild.strListNode [ chosenSkill ]
                effectiveRow <- row
                effectiveHouseName <- chosen
            else
                // LATENT BUG FIX: the Python original left result["house"] as
                // the ROLLED house name when "(standard Nobility benefits)" was
                // chosen, so the house extras guard (result["house"] != standard)
                // was true and the rolled house's talent/earnings/assets were
                // still applied. The fix: record the standard choice as the
                // effective house name so the extras are correctly skipped.
                effectiveHouseName <- standardBenefits
        | _ -> ()

        // The item spec reads the original result (the Python self.choices).
        let itemSpec = specsFor (Some result) |> List.find (fun s -> s.name = "item")
        let item = D3SocialStatus.readChoice choiceMap "item" (Some itemSpec)
        let c = D3SocialStatus.applyStatusRow faction input.lpSpent effectiveRow result.["roll"] item c

        // The house extras, from the effective house name.
        match tier with
        | Some t when not (String.IsNullOrEmpty effectiveHouseName) && effectiveHouseName <> standardBenefits ->
            let house = houseEntry t effectiveHouseName
            let houseName = Tables.getString "house" house
            let c = { c with bauhaus = { c.bauhaus with nobleHouse = Some houseName } }
            let houseRollText = D3SocialStatus.renderNode result.["house_roll"]
            let note = Tables.getString "note" house
            let c = Character.log $"Noble House: {houseName} (d20 {houseRollText}). {note}" c
            let c =
                match D3SocialStatus.getStringOpt "talent" house with
                | Some talent when not (String.IsNullOrEmpty talent) -> Talents.gain c talent
                | _ -> c
            let c =
                match D3SocialStatus.getIntOpt "earnings_delta" house with
                | Some delta when delta <> 0 -> Character.adjustEarnings delta None c
                | _ -> c
            let c =
                match D3SocialStatus.getIntOpt "corruption_soak" house with
                | Some soak when soak <> 0 ->
                    { c with capitol = { c.capitol with corruptionSoakDelta = c.capitol.corruptionSoakDelta + soak } }
                | _ -> c
            let assets = Tables.getInt "assets" house
            [ 1 .. assets ]
            |> List.fold (fun c _ -> Character.addAssets $"Assets from House {houseName}" c) c
        | _ -> c

    let decision : Decision =
        { D3SocialStatus.decision with
            prompt = prompt
            options = Some (fun _ -> optionsFor ())
            roll = Some (fun ctx -> D3SocialStatus.makeRollResult faction ctx.rng |> rollHouse ctx.rng)
            pick = Some (fun ctx optionId -> D3SocialStatus.makePickResult faction optionId |> rollHouse ctx.rng)
            choices = Some (fun ctx -> specsFor ctx.state.result)
            apply = applyBauhaus }
