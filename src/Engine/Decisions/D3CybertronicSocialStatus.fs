namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Decision 3, Cybertronic variant (d3_cybertronic_social_status.py): there
/// are no social castes, so Decision 3 rolls 1d6 on the Pillar Table instead.
/// The row gives a Pillar (AEM/RDM/SWI) and an employee type (VAC or TIFF),
/// two attribute points, a choice of one of two skills and the Pillar's
/// Earnings Rating; the row's name becomes the social status. One Life point
/// picks any VAC result, two pick any TIFF result.
///
/// The Earnings Rating is rolled (2d20 for a VAC, 1d20 for a TIFF: every die
/// that is not a Dark Symmetry Icon raises it by one, each Icon instead grants
/// two assets) at roll time and stored in the result, so apply stays pure.
/// The starting equipment table is keyed by Earnings Rating, not by status.
///
/// This variant replaces the core apply entirely (the Python original does not
/// call super().apply), so it is built from Decision.baseDecision rather than
/// from the core decision.
/// </summary>
module D3CybertronicSocialStatus =

    let private faction = Some "Cybertronic"

    let private prompt =
        "Roll 1d6 on the Pillar Table. One Life point selects any VAC " +
        "result; two Life points select any TIFF result. You choose one " +
        "of your Pillar's two skills. Your Earnings Rating is rolled " +
        "(2d20 for a VAC, 1d20 for a TIFF: every die that is not a Dark " +
        "Symmetry Icon raises it by one, each Icon instead grants two " +
        "assets), and it gives you the items, apparel and accommodation " +
        "from the Cybertronic Starting Equipment Table."

    /// The d20 face that shows the Dark Symmetry Icon.
    let private ICON = 20

    /// Assets granted by each Dark Symmetry Icon on the Earnings roll.
    let private ASSETS_PER_ICON = 2

    let private intListNode (items: int list) : JsonNode =
        let arr = JsonArray()
        for i in items do
            arr.Add(JsonValue.Create(i) :> JsonNode)
        arr :> JsonNode

    /// The starting equipment row of an Earnings Rating (clamped to the
    /// table's range). The Cybertronic table is keyed by earnings, not status.
    let private equipmentRowForEarnings (earnings: int) : JsonObject =
        let rows = D3SocialStatus.equipRows faction
        let highest = rows |> List.map (fun row -> Tables.getInt "earnings" row) |> List.max
        let rating = max 1 (min highest earnings)
        rows
        |> List.find (fun row -> Tables.getInt "earnings" row = rating)

    /// The Pillar's randomly determined Earnings Rating: the dice, the number
    /// of Dark Symmetry Icons, and the resulting rating.
    let private rollEarnings (rng: Random) (row: JsonObject) : int list * int * int =
        let diceCount = Tables.getInt "earnings_dice" row
        let dice = [ 1 .. diceCount ] |> List.map (fun _ -> Dice.d20 rng)
        let icons = dice |> List.filter (fun die -> die = ICON) |> List.length
        let earnings = Tables.getInt "earnings" row + List.length dice - icons
        dice, icons, earnings

    let private makeResult (rng: Random) (row: JsonObject) (roll: int option) (picked: bool) : JsonObject =
        let dice, icons, earnings = rollEarnings rng row
        let obj = JsonObject()
        match roll with
        | Some r -> obj.["roll"] <- JsonBuild.intNode r
        | None -> obj.["roll"] <- null
        obj.["status"] <- JsonBuild.strNode (Tables.getString "status" row)
        obj.["data"] <- row.DeepClone()
        obj.["picked"] <- JsonBuild.boolNode picked
        obj.["earnings_dice_roll"] <- intListNode dice
        obj.["earnings_icons"] <- JsonBuild.intNode icons
        obj.["earnings"] <- JsonBuild.intNode earnings
        obj

    /// The choice specs: the Pillar skill and the item of interest of the
    /// rolled Earnings Rating's equipment row.
    let private specsFor (result: JsonObject option) : ChoiceSpec list =
        match result with
        | None -> []
        | Some r ->
            let row = D3SocialStatus.asObj r.["data"]
            let status = Tables.getString "status" row
            let earnings = Tables.getInt "earnings" r
            let equip = equipmentRowForEarnings earnings
            [ { Choices.defaultSpec with
                  name = "skill"
                  label = $"Pillar skill: choose one ({status})"
                  kind = ChoiceKind.Select
                  count = Some 1
                  options = Tables.getStringList "skills" row }
              { Choices.defaultSpec with
                  name = "item"
                  label = "Pick one item of interest"
                  kind = ChoiceKind.Select
                  count = Some 1
                  options = Tables.getStringList "Items of Interest" equip } ]

    /// The Citizen talent, the XLR8 issue and the implants of the type.
    let private applyEmployeeBenefits (c: Character) (row: JsonObject) : Character =
        let hasCybertronicTalent = c.talents |> List.exists (fun name -> name.Contains("Cybertronic"))
        let c =
            if hasCybertronicTalent then
                Character.log "Employee of Cybertronic (Citizen talent) already granted" c
            else
                Talents.gain c "Employee of Cybertronic"
        let c =
            if Tables.getString "type" row = "VAC" then
                let c = Character.addEquipment "XLR8 Mark 1 (Employee of Cybertronic issue)" c
                let c = Character.raiseAttribute "Intelligence" 1 c
                let c = Character.raiseAttribute "Personality" -1 c
                Character.log "XLR8 Mark 1: Intelligence +1, Personality -1" c
            else
                let c = Character.addEquipment "XLR8 Mark 2 (Employee of Cybertronic issue)" c
                let c = Character.addEquipment "subreal receptor implant" c
                let c = Character.addEquipment "cell-link implant" c
                Character.log "XLR8 Mark 2, with subreal receptors and a cell link" c
        Character.log
            "Employee of Cybertronic: items you buy from Cybertronic have their Restriction Rating and cost reduced by one, and you have free access to subreality"
            c

    let private applyCybertronic (c: Character) (input: DecisionInput) : Character =
        let c = Character.spendLp input.lpSpent D3SocialStatus.title c
        let result =
            input.result
            |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
        let choiceMap = D3SocialStatus.toChoiceMap input.choices
        let row = D3SocialStatus.asObj result.["data"]
        let specs = specsFor (Some result) |> List.map (fun s -> s.name, s) |> Map.ofList
        let status = Tables.getString "status" row

        let c =
            (c, Tables.getStringList "Attribute Bonus" row)
            ||> List.fold (fun c attr -> Character.raiseAttribute attr 1 c)
        let skill = D3SocialStatus.readChoice choiceMap "skill" (Map.tryFind "skill" specs)
        let _, c = Character.trainSkill skill 1 "E" c

        let earnings = Tables.getInt "earnings" result
        let equip = equipmentRowForEarnings earnings
        let item = D3SocialStatus.readChoice choiceMap "item" (Map.tryFind "item" specs)
        let c = Character.addEquipment item c
        let c = Character.addEquipment (Tables.getString "Apparel" equip) c
        let lodgings = Tables.getString "Rented Lodgins" equip
        let c = Character.addEquipment $"Lodgings: {lodgings}" c
        let icons = Tables.getInt "earnings_icons" result
        let c =
            [ 1 .. icons * ASSETS_PER_ICON ]
            |> List.fold (fun c _ -> Character.addAssets $"Dark Symmetry Icon on the Earnings roll ({status})" c) c
        let c = Character.earningsFloor earnings c
        let c = { c with socialStatus = Some status }

        let pillar = Tables.getString "pillar" row
        let employeeType = Tables.getString "type" row
        let xlr8 = if employeeType = "VAC" then "XLR8 Mark 1" else "XLR8 Mark 2"
        let c =
            { c with
                cybertronic =
                    { c.cybertronic with
                        pillar = Some pillar
                        employeeType = Some employeeType
                        startingEarnings = earnings
                        xlr8 = Some xlr8 } }
        let c = applyEmployeeBenefits c row

        let rollText = D3SocialStatus.renderNode result.["roll"]
        let diceText = D3SocialStatus.renderNode result.["earnings_dice_roll"]
        let c = Character.log $"Pillar: {status} (rolled {rollText}, Earnings Rating {earnings} from {diceText})" c
        Character.log $"Cybertronic starting equipment for Earnings Rating {earnings}" c

    let decision : Decision =
        { Decision.baseDecision "d3" D3SocialStatus.title prompt with
            canRoll = true
            options = Some (fun _ ->
                D3SocialStatus.rows faction
                |> List.map (fun row ->
                    let status = Tables.getString "status" row
                    let earnings = Tables.getInt "earnings" row
                    let dice = Tables.getInt "earnings_dice" row
                    let employeeType = Tables.getString "type" row
                    { id = status
                      label = $"{status} (Earnings {earnings}+{dice}d20)"
                      lp = if employeeType = "VAC" then 1 else 2
                      action = "pick"
                      note = None }))
            roll = Some (fun ctx ->
                let roll = Dice.d6 ctx.rng
                match Tables.findRow (Tables.statusTable faction) roll with
                | None -> decisionError $"No Pillar row for roll {roll}"
                | Some row -> makeResult ctx.rng row (Some roll) false)
            pick = Some (fun ctx optionId ->
                match D3SocialStatus.rows faction |> List.tryFind (fun row -> Tables.getString "status" row = optionId) with
                | None -> decisionError $"Unknown Pillar result: {optionId}"
                | Some row -> makeResult ctx.rng row None true)
            choices = Some (fun ctx -> specsFor ctx.state.result)
            apply = applyCybertronic }
