namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// D8FinalCustomisation: the final customisation step (port of
/// d8_final_customisation.py).
///
/// Gain two Chronicle points; up to two Life points may be converted to two
/// Chronicle points each; each remaining Life point converts to an asset or a
/// skill increase (no skill more than once this way). Increase one attribute
/// by two or two attributes by one; increase two skills from 0 to 1; choose
/// one talent. Finally, derived stats are computed from the character sheet.
///
/// Capabilities: ExtraActions (the optional relationship roll/pick) +
/// PresentsChoices. needsResult is false: this step is a pure customisation
/// and needs no rolled result, though the relationship extra action stores its
/// pick in the result for the replay.
///
/// Life-point contract: unlike the other steps, apply computes the Life points
/// to spend from the player's conversion choices (lp_cp / lp_assets /
/// lp_skills) and spends them itself, exactly as the Python original does; it
/// does not read DecisionInput.lpSpent (which is zero here — no command of
/// this step charges Life points).
///
/// Deviation: the Python specs carry a "show_if" condition (the attribute
/// specs are shown according to attr_mode). ChoiceSpec has no such field, so
/// all specs are returned and apply reads only the answers relevant to the
/// chosen mode; the conditional display is a user-interface concern.
/// </summary>
module D8FinalCustomisation =

    let title = "Decision 8: Final Customisation"

    let prompt =
        "Gain two Chronicle points; up to two Life points may be converted " +
        "to two Chronicle points each; each remaining Life point converts to " +
        "an asset or a skill increase (no skill more than once this way). " +
        "Increase one attribute by two or two attributes by one; increase " +
        "two skills from 0 to 1; choose one talent. Finally, derived stats " +
        "are computed from the character sheet."

    // ------------------------------------------------------------------
    // Small helpers
    // ------------------------------------------------------------------

    let private relationshipRows () : JsonObject list =
        Tables.relationships ()
        |> Seq.choose (fun item -> match item with :? JsonObject as row -> Some row | _ -> None)
        |> Seq.toList

    /// The attribute names in table order (the order the Python dict kept).
    let private attributeNames (c: Character) : string list =
        Tables.attributes ()
        |> Seq.choose (fun item ->
            match item with
            | :? JsonObject as row -> Some (Tables.getString "name" row)
            | _ -> None)
        |> Seq.toList
        |> List.filter (fun n -> Map.containsKey n c.attributes)

    /// A number answer, clamped to [0, maximum]; a non-number is a rule error.
    let private readInt (choices: ChoiceMap) (name: string) (maximum: int) : int =
        let value =
            match Map.tryFind name choices with
            | None -> 0
            | Some (ChoiceAnswer.Number n) -> n
            | Some (ChoiceAnswer.Text s) ->
                match Int32.TryParse s with
                | true, n -> n
                | false, _ -> decisionError $"{name} must be a number"
            | Some (ChoiceAnswer.Multi _) -> decisionError $"{name} must be a number"
        max 0 (min value maximum)

    /// Render a string list the way a Python f-string rendered a list.
    let private pyList (items: string list) : string =
        let inner = items |> List.map (fun s -> $"'{s}'") |> String.concat ", "
        $"[{inner}]"

    // ------------------------------------------------------------------
    // ExtraActions: the optional relationship
    // ------------------------------------------------------------------

    let extraActions (ctx: DecisionContext) : ExtraActionItem list =
        if ctx.character.free then
            // the free method: the relationship is picked, not rolled
            relationshipRows ()
            |> List.map (fun row ->
                let roll = Tables.getInt "roll" row
                let rel = Tables.getString "relationship" row
                { id = $"relationship|{roll}"
                  label = $"Relationship ({roll}): {rel}"
                  lp = 0 })
        else
            [ { id = "relationship"
                label = "Roll a relationship (optional group rule)"
                lp = 0 } ]

    let runExtra (ctx: DecisionContext) (extraId: string) : JsonObject option =
        // needsResult is false, so there may be no recorded result yet
        let working =
            match ctx.state.result with
            | Some r -> r.DeepClone() :?> JsonObject
            | None -> JsonObject()
        if ctx.character.free && extraId.StartsWith("relationship|") then
            let raw = extraId.Substring("relationship|".Length)
            let row =
                relationshipRows ()
                |> List.tryFind (fun r -> string (Tables.getInt "roll" r) = raw)
                |> Option.defaultWith (fun () -> decisionError "Unknown action")
            working.["relationship_roll"] <- JsonBuild.intNode (Tables.getInt "roll" row)
            working.["relationship"] <- JsonBuild.strNode (Tables.getString "relationship" row)
            Some working
        elif extraId = "relationship" then
            let roll = Dice.d20 ctx.rng
            let row =
                relationshipRows ()
                |> List.tryFind (fun r -> Tables.getInt "roll" r = roll)
                |> Option.defaultWith (fun () -> decisionError "Unknown action")
            working.["relationship_roll"] <- JsonBuild.intNode roll
            working.["relationship"] <- JsonBuild.strNode (Tables.getString "relationship" row)
            Some working
        else
            decisionError "Unknown action"

    // ------------------------------------------------------------------
    // Choices (PresentsChoices)
    // ------------------------------------------------------------------

    let private attributeSpecs (c: Character) : ChoiceSpec list =
        let names = attributeNames c
        let one = "one attribute +2"
        let two = "two attributes +1 each"
        let specs = ResizeArray<ChoiceSpec>()
        specs.Add({
            Choices.defaultSpec with
                name = "attr_mode"
                label = "Attribute increases"
                kind = ChoiceKind.Select
                count = Some 1
                options = [ one; two ] })
        specs.Add({
            Choices.defaultSpec with
                name = "attr_one"
                label = "Attribute to increase by 2"
                kind = ChoiceKind.Select
                count = Some 1
                options = names })
        specs.Add({
            Choices.defaultSpec with
                name = "attr_two_a"
                label = "First attribute to increase by 1"
                kind = ChoiceKind.Select
                count = Some 1
                options = names
                distinctFrom = Some "attr_two_b" })
        specs.Add({
            Choices.defaultSpec with
                name = "attr_two_b"
                label = "Second attribute to increase by 1"
                kind = ChoiceKind.Select
                count = Some 1
                options = names })
        List.ofSeq specs

    let private skillSpecs (c: Character) : ChoiceSpec list =
        // only completely untrained skills may take the 0 -> 1 increase
        let untrained =
            Tables.skillNames
            |> Set.toList
            |> List.filter (fun name ->
                match Map.tryFind name c.skills with
                | None -> true
                | Some s -> s.expertise = 0 && s.focus = 0)
            |> List.sort
        let targets = [ "Expertise"; "Focus" ]
        let specs = ResizeArray<ChoiceSpec>()
        specs.Add({
            Choices.defaultSpec with
                name = "skill_1"
                label = "First skill increase (from 0 to 1)"
                kind = ChoiceKind.Select
                count = Some 1
                options = untrained
                distinctFrom = Some "skill_2" })
        specs.Add({
            Choices.defaultSpec with
                name = "skill_1_target"
                label = "First increase goes to"
                kind = ChoiceKind.Select
                count = Some 1
                options = targets })
        specs.Add({
            Choices.defaultSpec with
                name = "skill_2"
                label = "Second skill increase (from 0 to 1)"
                kind = ChoiceKind.Select
                count = Some 1
                options = untrained })
        specs.Add({
            Choices.defaultSpec with
                name = "skill_2_target"
                label = "Second increase goes to"
                kind = ChoiceKind.Select
                count = Some 1
                options = targets })
        List.ofSeq specs

    let private talentSpecs (c: Character) : ChoiceSpec list =
        let trained = c.skills |> Map.toList |> List.map fst |> List.sort
        let options = Brotherhood.artTalentOption c (Choices.talentsFor c trained)
        [ { Choices.defaultSpec with
              name = "talent"
              label = "One talent for any of your skills"
              kind = ChoiceKind.Select
              count = Some 1
              options = options } ]

    /// Life point conversions, standard method only.
    let private lifePointSpecs (c: Character) (pendingLp: int) : ChoiceSpec list =
        if c.pointBuy then
            [ { Choices.defaultSpec with
                  name = "lp_note"
                  label =
                      "Point Buy: leftover Life points are lost and may not " +
                      "be traded for assets, skills, or Chronicle points"
                  kind = ChoiceKind.Text
                  count = Some 1
                  options = [] } ]
        elif c.free then
            // the free method has no Life point rules
            []
        else
            let lp = c.lifePoints - pendingLp
            let specs = ResizeArray<ChoiceSpec>()
            specs.Add({
                Choices.defaultSpec with
                    name = "lp_cp"
                    label = $"Life points to Chronicle points (max 2, you have {lp})"
                    kind = ChoiceKind.Number
                    count = Some 1
                    minValue = Some 0
                    maxValue = Some (min 2 lp)
                    budget = Some "lp" })
            specs.Add({
                Choices.defaultSpec with
                    name = "lp_assets"
                    label = $"Life points to assets (you have {lp})"
                    kind = ChoiceKind.Number
                    count = Some 1
                    minValue = Some 0
                    maxValue = Some lp
                    budget = Some "lp" })
            specs.Add({
                Choices.defaultSpec with
                    name = "lp_skills"
                    label = "Life points to skill increases (one distinct skill each)"
                    kind = ChoiceKind.Multi
                    count = None
                    // the book allows converting a Life point to a skill
                    // increase, including skills the character does not have
                    // yet ("Further Life points maybe converted to assets or
                    // new Skills", core rulebook, Decision 8), so every skill
                    // is offered; listing them from the table also keeps
                    // recorded choices replayable
                    options = Tables.skillNames |> Set.toList |> List.sort
                    budget = Some "lp" })
            List.ofSeq specs

    /// Bauhaus Promotions: Earnings Rating increases cost the current rating
    /// each (each increase obtained separately); remaining Promotions buy
    /// Expertise 1 / Focus 1 in any skill.
    let private promotionSpecs (c: Character) : ChoiceSpec list =
        if c.faction <> Some "Bauhaus" || c.bauhaus.promotions <= 0 then []
        else
            let rating = c.earningsRating
            let promotions = c.bauhaus.promotions
            let mutable affordable = 0
            let mutable searching = true
            while searching do
                let n = affordable + 1
                let cost = n * rating + (n * affordable) / 2
                if cost <= promotions then affordable <- n
                else searching <- false
            let specs = ResizeArray<ChoiceSpec>()
            specs.Add({
                Choices.defaultSpec with
                    name = "promo_earnings"
                    label =
                        $"Promotions to Earnings Rating increases (each costs the current rating, {rating}; you have {promotions} Promotions)"
                    kind = ChoiceKind.Number
                    count = Some 1
                    minValue = Some 0
                    maxValue = Some affordable })
            let expOptions =
                Tables.skillNames
                |> Set.toList
                |> List.filter (fun s -> (Character.skill s c).expertise = 0)
                |> List.sort
            specs.Add({
                Choices.defaultSpec with
                    name = "promo_skill_e"
                    label = "Promotions for Expertise 1 in a skill (one Promotion each)"
                    kind = ChoiceKind.Multi
                    count = None
                    options = expOptions })
            let focOptions =
                Tables.skillNames
                |> Set.toList
                |> List.filter (fun s -> (Character.skill s c).focus = 0)
                |> List.sort
            specs.Add({
                Choices.defaultSpec with
                    name = "promo_skill_f"
                    label = "Promotions for Focus 1 in a skill (one Promotion each)"
                    kind = ChoiceKind.Multi
                    count = None
                    options = focOptions })
            List.ofSeq specs

    let private identitySpecs () : ChoiceSpec list =
        let specs = ResizeArray<ChoiceSpec>()
        specs.Add({
            Choices.defaultSpec with
                name = "character_name"
                label = "Character name (printed on the sheet)"
                kind = ChoiceKind.Text
                count = Some 1
                options = [] })
        specs.Add({
            Choices.defaultSpec with
                name = "traits"
                label = "Character traits (comma separated, optional)"
                kind = ChoiceKind.Text
                count = Some 1
                options = [] })
        List.ofSeq specs

    /// All the choice specs, in the Python order. pendingLp is the Life points
    /// already spent in this step (ctx.state.pendingLp, or DecisionInput.lpSpent
    /// when recomputing the specs inside apply).
    let choicesFor (c: Character) (pendingLp: int) : ChoiceSpec list =
        let specs =
            attributeSpecs c
            @ skillSpecs c
            @ talentSpecs c
            @ lifePointSpecs c pendingLp
            @ promotionSpecs c
            @ D8CartelSettlement.choices c
            @ identitySpecs ()
        match Brotherhood.aspectChoiceSpec c with
        | Some aspectSpec -> specs @ [ aspectSpec ]
        | None -> specs

    let choices (ctx: DecisionContext) : ChoiceSpec list =
        choicesFor ctx.character ctx.state.pendingLp

    // ------------------------------------------------------------------
    // Applying: a pure function of the recorded input
    // ------------------------------------------------------------------

    let private textAnswer (choices: ChoiceMap) (specs: Map<string, ChoiceSpec>) (name: string) : string =
        match Choices.choiceValue choices name (Map.tryFind name specs) with
        | ChoiceAnswer.Text s -> s
        | _ -> decisionError $"Invalid choice for {name}"

    let private applyAttributeIncreases (c: Character) (choices: ChoiceMap)
                                        (specs: Map<string, ChoiceSpec>) : Character =
        let mode = textAnswer choices specs "attr_mode"
        if mode.StartsWith("one") then
            Character.raiseAttribute (textAnswer choices specs "attr_one") 2 c
        else
            let first = textAnswer choices specs "attr_two_a"
            let second = textAnswer choices specs "attr_two_b"
            if first = second then decisionError "Choose two different attributes"
            let c = Character.raiseAttribute first 1 c
            Character.raiseAttribute second 1 c

    /// Two skills from 0 to 1, in Expertise or Focus as chosen.
    let private applySkillIncreases (c: Character) (choices: ChoiceMap)
                                    (specs: Map<string, ChoiceSpec>) : Character =
        let bump (c: Character) (index: int) : Character =
            let skill = textAnswer choices specs $"skill_{index}"
            let target = textAnswer choices specs $"skill_{index}_target"
            Character.bumpSkillFromZero skill (if target = "Focus" then "F" else "E") c
        let c = bump c 1
        bump c 2

    let private applyTalent (c: Character) (choices: ChoiceMap)
                            (specs: Map<string, ChoiceSpec>) : Character =
        match Map.tryFind "talent" specs with
        | Some talentSpec when not (List.isEmpty talentSpec.options) ->
            Talents.gain c (textAnswer choices specs "talent")
        | _ -> c

    /// Life points to Chronicle points, assets or skill ranks (standard method
    /// only). Returns how many Life points were converted and the new character.
    let private convertLifePoints (c: Character) (choices: ChoiceMap)
                                  (specs: Map<string, ChoiceSpec>) : int * Character =
        if c.pointBuy || c.free then (0, c)
        else
            let available = c.lifePoints
            let chronicle = readInt choices "lp_cp" (min 2 available)
            let assets = readInt choices "lp_assets" (available - chronicle)
            // a vow of poverty refuses converted assets (raises on failure)
            Brotherhood.refuseAssets c assets
            let skillsSpec =
                Map.tryFind "lp_skills" specs
                |> Option.defaultWith (fun () -> decisionError "Missing lp_skills spec")
            let skills = Choices.multiValues choices skillsSpec false
            if chronicle + assets + List.length skills > available then
                decisionError "Not enough Life points left for conversions"
            let c = { c with chroniclePoints = c.chroniclePoints + 2 * chronicle }
            let c =
                (c, [ 1 .. assets ])
                ||> List.fold (fun c _ -> Character.addAssets "Converted a Life point" c)
            let c =
                (c, skills)
                ||> List.fold (fun c skill ->
                    let _, c' = Character.trainSkill skill 1 "E" c
                    c')
            (chronicle + assets + List.length skills, c)

    /// Bauhaus: Promotions buy Earnings Rating and bonus skill ranks.
    let private spendPromotions (c: Character) (choices: ChoiceMap)
                                (specs: Map<string, ChoiceSpec>) : Character =
        match Map.tryFind "promo_earnings" specs with
        | None -> c
        | Some promoSpec ->
            let maxInc = promoSpec.maxValue |> Option.defaultValue 0
            let increases = readInt choices "promo_earnings" maxInc
            let rating = c.earningsRating
            let earningsCost = increases * rating + (increases * (increases - 1)) / 2
            let expertsSpec =
                Map.tryFind "promo_skill_e" specs
                |> Option.defaultWith (fun () -> decisionError "Missing promo_skill_e spec")
            let focusSpec =
                Map.tryFind "promo_skill_f" specs
                |> Option.defaultWith (fun () -> decisionError "Missing promo_skill_f spec")
            let mutable experts = Choices.multiValues choices expertsSpec false
            let mutable focus = Choices.multiValues choices focusSpec false
            // a skill already raised above cannot also be bought here
            let taken =
                [ Map.tryFind "skill_1" choices; Map.tryFind "skill_2" choices ]
                |> List.choose (fun a ->
                    match a with
                    | Some (ChoiceAnswer.Text s) -> Some s
                    | _ -> None)
                |> Set.ofList
            experts <- experts |> List.filter (fun s -> not (Set.contains s taken))
            focus <- focus |> List.filter (fun s -> not (Set.contains s taken))
            let totalCost = earningsCost + List.length experts + List.length focus
            if totalCost > c.bauhaus.promotions then
                decisionError "Not enough Promotions for these spends"
            let newPromotions = c.bauhaus.promotions - totalCost
            let c = { c with bauhaus = { c.bauhaus with promotions = newPromotions } }
            let c =
                (c, [ 1 .. increases ])
                ||> List.fold (fun c _ -> Character.adjustEarnings 1 None c)
            let c =
                (c, experts)
                ||> List.fold (fun c skill ->
                    if (Character.skill skill c).expertise = 0 then
                        Character.bumpSkillFromZero skill "E" c
                    else c)
            let c =
                (c, focus)
                ||> List.fold (fun c skill ->
                    if (Character.skill skill c).focus = 0 then
                        Character.bumpSkillFromZero skill "F" c
                    else c)
            if earningsCost <> 0 || not (List.isEmpty experts) || not (List.isEmpty focus) then
                let expertsText = pyList experts
                let focusText = pyList focus
                Character.log
                    $"Spent Promotions: +{increases} Earnings Rating, Expertise 1 in {expertsText}, Focus 1 in {focusText} (now {newPromotions} left)"
                    c
            else c

    let private applyIdentity (c: Character) (choices: ChoiceMap) : Character =
        let name =
            match Map.tryFind "character_name" choices with
            | Some (ChoiceAnswer.Text s) -> s.Trim()
            | _ -> ""
        let c = { c with name = name }
        let raw =
            match Map.tryFind "traits" choices with
            | Some (ChoiceAnswer.Text s) -> s.Trim()
            | _ -> ""
        if raw = "" then c
        else
            (c, raw.Split(','))
            ||> Array.fold (fun c t -> Character.addTrait (t.Trim()) c)

    let private applyRelationship (c: Character) (result: JsonObject option) : Character =
        match result with
        | None -> c
        | Some res ->
            match CareerTables.tryGetString "relationship" res with
            | Some rel when rel <> "" ->
                let c = { c with relationship = Some rel }
                let rollText =
                    match res.["relationship_roll"] with
                    | null -> "?"
                    | n -> CareerTables.pyNodeText n
                Character.log $"Relationship ({rollText}): {rel}" c
            | _ -> c

    let private logDerivedStats (c: Character) : Character =
        let d = DerivedStats.derive c
        Character.log
            $"Derived stats: ranged damage +{d.rangedBonus}, close combat damage +{d.closeCombatBonus}, influence +{d.influence}, mental wounds {d.mentalWounds}, assets {d.assets}"
            c

    /// Apply the player's choices, once. Pure. The specs are recomputed from
    /// the character as it stands before applying, as the Python original did.
    let apply (c: Character) (input: DecisionInput) : Character =
        let choices = CareerChoices.choiceMapOf input.choices
        let specs =
            choicesFor c input.lpSpent
            |> List.map (fun s -> s.name, s)
            |> Map.ofList
        let c = applyAttributeIncreases c choices specs
        let c = applySkillIncreases c choices specs
        let c = applyTalent c choices specs
        let spent, c = convertLifePoints c choices specs
        let c = spendPromotions c choices specs
        let c = D8CartelSettlement.apply c choices specs
        let c = Brotherhood.applyAspectChoice c choices (Map.tryFind "art_aspect" specs)
        // the Life points are spent here (computed from the conversions), as
        // the Python original did — DecisionInput.lpSpent is zero for this step
        let c = Character.spendLp spent "final customisation" c
        let c = { c with chroniclePoints = c.chroniclePoints + 2 }
        let c = applyIdentity c choices
        let c = applyRelationship c input.result
        logDerivedStats c

    // ------------------------------------------------------------------
    // The Decision value
    // ------------------------------------------------------------------

    let decision : Decision =
        { Decision.baseDecision "d8" title prompt with
            needsResult = false
            extraActions = Some extraActions
            runExtra = Some runExtra
            choices = Some choices
            apply = apply }
