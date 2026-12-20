namespace MC3.Engine.Decisions

open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Decision 3, Mishima variant (d3_mishima_social_status.py): a caste-based
/// 2d6 table. A roll of 6-8 offers a choice between Guildsman (commoner) and
/// Ronin/Life (samurai). One Life point picks any result up to High
/// Shareholder; two pick Samurai Lord. Persecuted statuses are flagged on the
/// character.
///
/// Unlike the Python original, which updates self.result before calling
/// super().apply, apply here is pure: it computes the effective result (the
/// chosen caste's row) from the recorded input and builds the item spec from
/// that effective status, which is what the Python self.choices(character)
/// reads after the update.
/// </summary>
module D3MishimaSocialStatus =

    let private faction = Some "Mishima"

    let private prompt =
        "Roll 2d6 on the Mishiman Social Status Table. On a 6-8, choose " +
        "Guildsman (commoner) or Ronin/Life (samurai). One Life point " +
        "selects any result up to High Shareholder; two Life points " +
        "select Samurai Lord."

    /// The status rows covering a roll; a 6-8 covers two (the caste choice).
    let private rollMishima (ctx: DecisionContext) : JsonObject =
        let roll = Dice.d6x2 ctx.rng
        let covering = D3SocialStatus.rowsForRoll faction roll
        if List.isEmpty covering then
            decisionError $"No social status row for roll {roll}"
        let primary = List.head covering
        let obj = JsonObject()
        obj.["roll"] <- JsonBuild.intNode roll
        obj.["status"] <- JsonBuild.strNode (Tables.getString "status" primary)
        obj.["data"] <- primary.DeepClone()
        if List.length covering > 1 then
            let alternatives =
                covering |> List.map (fun row -> Tables.getString "status" row)
            obj.["alternatives"] <- JsonBuild.strListNode alternatives
        obj

    let private optionsFor () : OptionItem list =
        D3SocialStatus.rows faction
        |> List.map (fun row ->
            let status = Tables.getString "status" row
            let earnings = Tables.getInt "earnings" row
            let assets = Tables.getInt "assets" row
            { id = status
              label = $"{status} (Earnings {earnings}, Assets {assets})"
              lp = if status = "Samurai Lord" then 2 else 1
              action = "pick"
              note = None })

    /// The caste-choice spec offered when a roll covers several statuses.
    let private variantSpec (alternatives: string list) : ChoiceSpec =
        { Choices.defaultSpec with
            name = "status_variant"
            label = "Rolled 6-8: choose your status/caste"
            kind = ChoiceKind.Select
            count = Some 1
            options = alternatives }

    let private choicesFor (result: JsonObject option) : ChoiceSpec list =
        match result with
        | Some r ->
            let alternatives = Tables.getStringList "alternatives" r
            if List.isEmpty alternatives then
                D3SocialStatus.specsFor faction result
            else
                // LATENT BUG FIX: the Python original built the item spec from
                // the primary (rolled) status, but apply() validates against
                // the CHOSEN status's items. When the caste choice switches
                // between disjoint item lists (Guildsman vs Ronin/Life), a
                // primary-list item fails validation. The fix: offer the union
                // of all alternatives' items so every shown option is valid
                // for at least one choice, and apply() validates against the
                // chosen status specifically.
                let allItems =
                    alternatives
                    |> List.collect (fun status ->
                        Tables.getStringList "Items of Interest"
                            (D3SocialStatus.equipmentRow faction status))
                    |> List.distinct
                let itemSpec =
                    { Choices.defaultSpec with
                        name = "item"
                        label = "Pick one item of interest"
                        kind = ChoiceKind.Select
                        count = Some 1
                        options = allItems }
                variantSpec alternatives :: [ itemSpec ]
        | None -> D3SocialStatus.specsFor faction result

    let private applyMishima (c: Character) (input: DecisionInput) : Character =
        let result =
            input.result
            |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
        let choiceMap = D3SocialStatus.toChoiceMap input.choices
        // The caste choice: resolve the effective result (the Python original
        // updates self.result here, so its item spec reads the chosen status).
        let alternatives = Tables.getStringList "alternatives" result
        let effective =
            if List.isEmpty alternatives then result
            else
                let chosen =
                    D3SocialStatus.readChoice choiceMap "status_variant"
                        (Some { variantSpec alternatives with label = ""; count = None })
                let chosenRow =
                    D3SocialStatus.rows faction
                    |> List.find (fun row -> Tables.getString "status" row = chosen)
                let r = D3SocialStatus.cloneObj result
                r.["status"] <- JsonBuild.strNode chosen
                r.["data"] <- chosenRow.DeepClone()
                r
        let status = Tables.getString "status" effective
        let item =
            D3SocialStatus.readChoice choiceMap "item"
                (Some (D3SocialStatus.itemSpec faction status))
        let row = D3SocialStatus.asObj effective.["data"]
        let c = D3SocialStatus.applyStatusRow faction input.lpSpent row effective.["roll"] item c
        let assets = Tables.getInt "assets" row
        let c =
            [ 1 .. assets ]
            |> List.fold (fun c _ -> Character.addAssets $"Assets from social status ({status})" c) c
        if D3SocialStatus.getBool "persecuted" row then
            Character.addPersecution $"Status '{status}' is persecuted by the samurai class" c
        else
            c

    let decision : Decision =
        { D3SocialStatus.decision with
            prompt = prompt
            options = Some (fun _ -> optionsFor ())
            roll = Some rollMishima
            pick = Some (fun _ optionId -> D3SocialStatus.makePickResult faction optionId)
            choices = Some (fun ctx -> choicesFor ctx.state.result)
            apply = applyMishima }
