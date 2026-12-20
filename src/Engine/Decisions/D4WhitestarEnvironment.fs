namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Decision 4, Whitestar variant (d4_whitestar_environment.py): the Whitestar
/// Environment Table (1d6) and, on a 4-6, the Heritage Table (1d6 on the column
/// the environment names) place the character in one of the Federation's
/// regions. The region gives a choice of two attributes and two skills, an
/// Earnings Rating adjustment and an item of interest.
///
/// Several regions print the Earnings roll as a lost die glyph; only a d20 has
/// a Dark Symmetry Icon, so those regions are rolled on a d20 and a 20 raises
/// the rating, as the plain reading of the rule.
///
/// In the free method the region is picked from the Heritage Table column as a
/// pending pick (stage = "region"); the earnings die rolls with it.
/// </summary>
module D4WhitestarEnvironment =

    let private prompt =
        "Roll 1d6 on the Whitestar Environment Table; on a 4-6 also roll " +
        "1d6 on the relevant column of the Heritage Table for your region. " +
        "One Life point chooses the environment. Gain +1 to one of the " +
        "region's two listed attributes, one rank in one of its two skills, " +
        "its Earnings Rating adjustment and one item of interest."

    /// The Dark Symmetry Icon face of a d20.
    let private DARK_SYMMETRY_ICON = 20

    // ------------------------------------------------------------------
    // Table access
    // ------------------------------------------------------------------

    let private environmentRows () : JsonObject list =
        Tables.environmentWhitestar() |> D4Environment.toObjList

    let private environmentRowForRoll (roll: int) : JsonObject =
        environmentRows ()
        |> List.tryFind (fun row -> Tables.coversRoll row roll)
        |> Option.defaultWith (fun () -> decisionError $"No Whitestar environment for roll {roll}")

    let private region (name: string) : JsonObject =
        Tables.regionsWhitestar()
        |> D4Environment.toObjList
        |> List.tryFind (fun row -> Tables.getString "region" row = name)
        |> Option.defaultWith (fun () -> decisionError $"Unknown Whitestar region: {name}")

    let private heritageRegion (column: string) (roll: int) : string =
        let row =
            Tables.heritageWhitestar()
            |> D4Environment.toObjList
            |> List.tryFind (fun r -> Tables.coversRoll r roll)
        match row with
        | None -> decisionError $"No heritage row for roll {roll}"
        | Some r -> Tables.getString column r

    /// The region's Earnings Rating rule (an empty object when it has none).
    let private earningsRuleOf (reg: JsonObject) : JsonObject =
        match reg.["earnings"] with
        | :? JsonObject as o -> o
        | _ -> JsonObject()

    /// The earnings die of a region: a d6 when the rule says so, else a d20.
    let private rollEarningsDie (rng: Random) (regionName: string) : int =
        let rule = earningsRuleOf (region regionName)
        if Tables.getInt "die" rule = 6 then Dice.d6 rng else Dice.d20 rng

    let private getIntList (key: string) (row: JsonObject) : int list =
        match row.[key] with
        | :? JsonArray as arr ->
            arr
            |> Seq.choose (fun item ->
                match item with
                | :? JsonValue as v ->
                    match v.TryGetValue<int>() with
                    | true, i -> Some i
                    | false, _ -> None
                | _ -> None)
            |> Seq.toList
        | _ -> []

    // ------------------------------------------------------------------
    // Result building
    // ------------------------------------------------------------------

    /// Resolve an environment row into a result. With a heritage column the
    /// region comes from the Heritage Table (rolled, or a pending pick in the
    /// free method); the earnings die rolls once the region is known.
    let private resolve (rng: Random) (c: Character) (row: JsonObject) : JsonObject =
        let obj = JsonObject()
        obj.["roll"] <- JsonBuild.intNode (Tables.getInt "roll" row)
        obj.["environment"] <- JsonBuild.strNode (Tables.getString "Environment" row)
        obj.["data"] <- row.DeepClone()
        match D4Environment.getStringOpt "heritage column" row with
        | Some column when not (String.IsNullOrEmpty column) ->
            obj.["heritage_column"] <- JsonBuild.strNode column
            if c.free then
                // the free method: the region is picked from the Heritage
                // Table column as a pending pick; the earnings die rolls with it
                obj.["stage"] <- JsonBuild.strNode "region"
                obj
            else
                let heritageRoll = Dice.d6 rng
                obj.["heritage_roll"] <- JsonBuild.intNode heritageRoll
                let regionName = heritageRegion column heritageRoll
                obj.["region"] <- JsonBuild.strNode regionName
                obj.["earnings_roll"] <- JsonBuild.intNode (rollEarningsDie rng regionName)
                obj
        | _ ->
            let regionName = Tables.getString "region" row
            obj.["region"] <- JsonBuild.strNode regionName
            obj.["earnings_roll"] <- JsonBuild.intNode (rollEarningsDie rng regionName)
            obj

    let private optionsFor () : OptionItem list =
        environmentRows ()
        |> List.map (fun row ->
            let env = Tables.getString "Environment" row
            let whitestar = Tables.getString "Whitestar" row
            { id = env
              label = $"{env}: {whitestar}"
              lp = 1
              action = "pick"
              note = None })

    // ------------------------------------------------------------------
    // The free method: the region is picked from the Heritage Table
    // ------------------------------------------------------------------

    let private isPendingRegionPick (c: Character) (result: JsonObject option) : bool =
        c.free
        && (match result with
            | Some r -> Tables.getString "stage" r = "region"
            | None -> false)

    // ------------------------------------------------------------------
    // Choice specs
    // ------------------------------------------------------------------

    let private specsFor (c: Character) (result: JsonObject option) : ChoiceSpec list =
        match result with
        | None -> []
        | Some r when isPendingRegionPick c (Some r) -> []
        | Some r ->
            let reg = region (Tables.getString "region" r)
            [ { Choices.defaultSpec with
                  name = "attribute"
                  label = "Attribute bonus (+1): choose one"
                  kind = ChoiceKind.Select
                  count = Some 1
                  options = Tables.getStringList "Attribute Bonus" reg }
              { Choices.defaultSpec with
                  name = "skill"
                  label = "Skill (+1 rank): choose one"
                  kind = ChoiceKind.Select
                  count = Some 1
                  options = Tables.getStringList "skills" reg }
              { Choices.defaultSpec with
                  name = "item"
                  label = "Item of interest: pick one"
                  kind = ChoiceKind.Select
                  count = Some 1
                  options = Tables.getStringList "items" reg } ]

    // ------------------------------------------------------------------
    // Applying
    // ------------------------------------------------------------------

    /// The region's Earnings Rating adjustment (none if it misses).
    let private applyEarnings (c: Character) (reg: JsonObject) (roll: int option) : Character =
        let rule = earningsRuleOf reg
        let regionName = Tables.getString "region" reg
        match roll with
        | None -> c
        | Some r ->
            if D4Environment.getBool "dark_symmetry_icon" rule then
                if r <> DARK_SYMMETRY_ICON then
                    Character.log $"{regionName}: Earnings Rating unchanged (d20 {r})" c
                else
                    let c = Character.adjustEarnings 1 None c
                    let cause = Tables.getString "cause" rule
                    Character.log $"{regionName}: Earnings Rating +1 (Dark Symmetry Icon) - it is due to {cause}, which may cause trouble in the future" c
            elif List.contains r (getIntList "increase" rule) then
                let c = Character.adjustEarnings 1 None c
                Character.log $"{regionName}: Earnings Rating +1 (d6 {r})" c
            else
                Character.log $"{regionName}: Earnings Rating unchanged (d6 {r})" c

    let private applyWhitestar (c: Character) (input: DecisionInput) : Character =
        let c = Character.spendLp input.lpSpent D4Environment.title c
        let result =
            input.result
            |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
        let choiceMap = D4Environment.toChoiceMap input.choices
        let specs = specsFor c (Some result) |> List.map (fun s -> s.name, s) |> Map.ofList
        let regionName = Tables.getString "region" result
        let reg = region regionName

        let attribute = D4Environment.readChoice choiceMap "attribute" (Map.tryFind "attribute" specs)
        let c = Character.raiseAttribute attribute 1 c
        let skill = D4Environment.readChoice choiceMap "skill" (Map.tryFind "skill" specs)
        let _, c = Character.trainSkill skill 1 "E" c
        let item = D4Environment.readChoice choiceMap "item" (Map.tryFind "item" specs)
        let c = Character.addEquipment item c
        let environmentName = Tables.getString "environment" result
        let c = { c with environment = Some environmentName }

        let fromText =
            match D4Environment.getIntOpt "roll" result with
            | Some r when r <> 0 -> $"rolled {r} on the Environment Table"
            | _ -> "environment chosen"
        let fromText =
            match D4Environment.getIntOpt "heritage_roll" result with
            | Some hr when hr <> 0 ->
                let column = Tables.getString "heritage_column" result
                fromText + $", {hr} on the {column} column of the Heritage Table"
            | _ -> fromText
        let c = Character.log $"Region: {regionName} ({fromText})" c
        let c = applyEarnings c reg (D4Environment.getIntOpt "earnings_roll" result)
        if c.whitestar.familyContact then
            Character.log $"Your family's sphere of influence as a contact is {regionName}" c
        else
            c

    // ------------------------------------------------------------------
    // The decision
    // ------------------------------------------------------------------

    let decision : Decision =
        { D4Environment.decision with
            prompt = prompt
            pendingPrompt = "Choose your region"
            options = Some (fun _ -> optionsFor ())
            roll = Some (fun ctx -> resolve ctx.rng ctx.character (environmentRowForRoll (Dice.d6 ctx.rng)))
            pick = Some (fun ctx optionId ->
                match environmentRows () |> List.tryFind (fun row -> Tables.getString "Environment" row = optionId) with
                | None -> decisionError $"Unknown environment: {optionId}"
                | Some row ->
                    let resolved = resolve ctx.rng ctx.character row
                    resolved.["roll"] <- null
                    resolved.["picked"] <- JsonBuild.boolNode true
                    resolved)
            pendingPick = Some (fun ctx -> isPendingRegionPick ctx.character ctx.state.result)
            pendingOptions = Some (fun ctx ->
                match ctx.state.result with
                | None -> []
                | Some result ->
                    let column = Tables.getString "heritage_column" result
                    let mutable seen = Set.empty
                    Tables.heritageWhitestar()
                    |> D4Environment.toObjList
                    |> List.choose (fun row ->
                        let regionName = Tables.getString column row
                        if String.IsNullOrEmpty regionName || Set.contains regionName seen then
                            None
                        else
                            seen <- Set.add regionName seen
                            let roll = Tables.getInt "roll" row
                            Some { id = $"region|{roll}"
                                   label = regionName
                                   lp = 0
                                   action = "pick"
                                   note = None }))
            pickPending = Some (fun ctx optionId ->
                let result =
                    ctx.state.result
                    |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
                let kind, raw = D4Environment.partition '|' optionId
                let isDigit = not (String.IsNullOrEmpty raw) && raw |> Seq.forall Char.IsDigit
                if kind <> "region" || not isDigit then
                    decisionError $"Unknown region: {optionId}"
                let roll = int raw
                let column = Tables.getString "heritage_column" result
                let regionName = heritageRegion column roll
                let r = D4Environment.cloneObj result
                r.["heritage_roll"] <- JsonBuild.intNode roll
                r.["region"] <- JsonBuild.strNode regionName
                r.["earnings_roll"] <- JsonBuild.intNode (rollEarningsDie ctx.rng regionName)
                r.Remove("stage") |> ignore
                r)
            choices = Some (fun ctx -> specsFor ctx.character ctx.state.result)
            apply = applyWhitestar }
