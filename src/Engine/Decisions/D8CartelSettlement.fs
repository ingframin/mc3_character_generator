namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Decision 8: the Cartel's property, services and assets (book pp. 19-34).
/// (Port of d8_cartel_settlement.py.)
///
/// A character who has joined the Cartel may put the assets final
/// customisation leaves them towards the chapter's property, retainers and
/// site security, and may register a micro-corp of their own. Everything here
/// is priced from tables/cartel_settlement.json; no dice are rolled.
///
/// This is a helper module, not a lifepath step: Decision 8
/// (D8FinalCustomisation.fs) folds these specs into its own choices and calls
/// `apply` from its own apply. Costs are paid out of the assets the character
/// holds as notes (the ones education, events and Life point conversions
/// grant), because the asset total the sheet derives also counts Personality,
/// which is not spent here.
/// </summary>
module D8CartelSettlement =

    let CORP = "founded a micro-corp (registration fee of one asset)"
    let NO_CORP = "(no micro-corp)"

    /// Whether the Cartel chapter's settlement applies to this character.
    let applies (c: Character) : bool = c.affiliation = Some "Cartel"

    /// Assets the character can put towards an acquisition.
    let assets (c: Character) : int = List.length c.assetNotes

    // ------------------------------------------------------------------
    // The forms
    // ------------------------------------------------------------------

    /// Option text -> property row, priced as the table prints it.
    let propertyOptions () : (string * JsonObject) list =
        match Tables.cartelSettlement().["property"] with
        | :? JsonArray as arr ->
            arr
            |> Seq.choose (fun item -> match item with :? JsonObject as p -> Some p | _ -> None)
            |> Seq.map (fun p ->
                let typeName = Tables.getString "type" p
                let cost = Tables.getInt "cost" p
                let maintenance = Tables.getInt "maintenance" p
                $"{typeName} (Cost {cost}, Maintenance {maintenance}/month)", p)
            |> Seq.toList
        | _ -> []

    /// Option text -> retainer/service row.
    let serviceOptions () : (string * JsonObject) list =
        match Tables.cartelSettlement().["services"] with
        | :? JsonArray as arr ->
            arr
            |> Seq.choose (fun item -> match item with :? JsonObject as s -> Some s | _ -> None)
            |> Seq.map (fun s ->
                let profession = Tables.getString "profession" s
                let cost = Tables.getInt "cost" s
                let maintenance = Tables.getInt "maintenance" s
                $"{profession} (Cost {cost}, Maintenance {maintenance}/month)", s)
            |> Seq.toList
        | _ -> []

    /// Option text -> site security upgrade row.
    let securityOptions () : (string * JsonObject) list =
        match Tables.cartelSettlement().["site_security"] with
        | :? JsonArray as arr ->
            arr
            |> Seq.choose (fun item -> match item with :? JsonObject as u -> Some u | _ -> None)
            |> Seq.map (fun u ->
                let upgrade = Tables.getString "upgrade" u
                let cost = Tables.getInt "cost" u
                $"{upgrade} (Cost {cost})", u)
            |> Seq.toList
        | _ -> []

    /// Property, services, site security and the micro-corp choice specs.
    let choices (c: Character) : ChoiceSpec list =
        if not (applies c) then []
        else
            let held = assets c
            let propertySpec = {
                Choices.defaultSpec with
                    name = "cartel_property"
                    label =
                        $"Cartel property: deposit and first month in assets, then Maintenance each month (you hold {held} assets)"
                    kind = ChoiceKind.Multi
                    count = None
                    options = propertyOptions () |> List.map fst }
            let servicesSpec = {
                Choices.defaultSpec with
                    name = "cartel_services"
                    label = "Cartel services and retainers to hire (Cost in assets, then Maintenance each month)"
                    kind = ChoiceKind.Multi
                    count = None
                    options = serviceOptions () |> List.map fst }
            let securitySpec = {
                Choices.defaultSpec with
                    name = "cartel_security"
                    label = "Site security to fit to your property (Cost in assets)"
                    kind = ChoiceKind.Multi
                    count = None
                    options = securityOptions () |> List.map fst }
            let corpSpec = {
                Choices.defaultSpec with
                    name = "cartel_corp"
                    label = "Found your own micro-corp (registration is no more than one asset)"
                    kind = ChoiceKind.Select
                    count = Some 1
                    options = [ NO_CORP; CORP ] }
            [ propertySpec; servicesSpec; securitySpec; corpSpec ]

    // ------------------------------------------------------------------
    // Applying
    // ------------------------------------------------------------------

    /// The rows behind a multi-select answer (d8_cartel_settlement._picked).
    let private picked (choices: ChoiceMap) (specs: Map<string, ChoiceSpec>) (name: string)
                       (options: (string * JsonObject) list) : JsonObject list =
        match Map.tryFind name specs with
        | None -> []
        | Some spec ->
            let values =
                match Map.tryFind name choices with
                | None -> []
                | Some (ChoiceAnswer.Multi vals) -> vals
                | Some (ChoiceAnswer.Text s) -> [ s ]
                | Some (ChoiceAnswer.Number n) -> [ string n ]
            let optionMap = Map.ofList options
            values
            |> List.iter (fun value ->
                if not (List.contains value spec.options) || not (Map.containsKey value optionMap) then
                    decisionError $"Invalid choice for {name}: {value}")
            values |> List.map (fun value -> optionMap.[value])

    /// The single answer to a select spec (d8_cartel_settlement._chosen).
    let private chosen (choices: ChoiceMap) (specs: Map<string, ChoiceSpec>) (name: string) : string =
        match Map.tryFind name specs with
        | None -> ""
        | Some spec ->
            let value =
                match Map.tryFind name choices with
                | Some (ChoiceAnswer.Text s) -> s
                | Some (ChoiceAnswer.Number n) -> string n
                | _ -> ""
            if not (List.contains value spec.options) then
                decisionError $"Invalid choice for {name}: {value}"
            value

    /// Pay an acquisition out of the assets the character holds.
    let private spend (c: Character) (cost: int) : Character =
        let available = List.length c.assetNotes
        if cost > available then
            decisionError $"Not enough assets: {cost} needed, {available} held"
        // del character.asset_notes[available - cost:]
        let kept = c.assetNotes |> List.take (available - cost)
        let c = { c with assetNotes = kept }
        { c with cartel = { c.cartel with assetsSpent = c.cartel.assetsSpent + cost } }

    /// The chapter's spending rules, on the sheet with the character.
    let private logRules (c: Character) (table: JsonObject) (corp: bool) : Character =
        let bribery = match table.["bribery"] with :? JsonObject as b -> b | _ -> JsonObject()
        let retainer = match table.["retainers"] with :? JsonObject as r -> r | _ -> JsonObject()
        let income = match table.["micro_corp"] with :? JsonObject as m -> m | _ -> JsonObject()
        let briberyRule = Tables.getString "rule" bribery
        let c = Character.log $"Bribery (Cartel): {briberyRule}" c
        let baseCost = Tables.getInt "base_cost" retainer
        let costPerExpertise = Tables.getInt "cost_per_expertise" retainer
        let baseRestriction = Tables.getInt "base_restriction" retainer
        let maintenance = JsonBuild.valueText retainer.["maintenance"]
        let c =
            Character.log
                $"Retainers: Cost {baseCost} + {costPerExpertise} per Expertise rank, Restriction {baseRestriction}, Maintenance {maintenance}"
                c
        if corp then
            let profitabilityTest = Tables.getString "profitability_test" income
            let incomePerSuccess = Tables.getInt "income_per_success" income
            let momentumIncome = Tables.getInt "momentum_income" income
            Character.log
                $"Micro-corp: {profitabilityTest} Test each month, {incomePerSuccess} levels of income per success (+{momentumIncome} with Momentum)"
                c
        else c

    /// Charge the assets and record what was acquired. Pure.
    let apply (c: Character) (choices: ChoiceMap) (specs: Map<string, ChoiceSpec>) : Character =
        if not (applies c) then c
        else
            let table = Tables.cartelSettlement ()
            let properties = picked choices specs "cartel_property" (propertyOptions ())
            let services = picked choices specs "cartel_services" (serviceOptions ())
            let security = picked choices specs "cartel_security" (securityOptions ())
            let corp = chosen choices specs "cartel_corp" = CORP
            let mutable total =
                (properties |> List.sumBy (fun p -> Tables.getInt "cost" p))
                + (services |> List.sumBy (fun s -> Tables.getInt "cost" s))
                + (security |> List.sumBy (fun u -> Tables.getInt "cost" u))
            if corp then
                let microCorp =
                    match table.["micro_corp"] with
                    | :? JsonObject as m -> m
                    | _ -> JsonObject()
                total <- total + Tables.getInt "registration_fee" microCorp
            let c = if total <> 0 then spend c total else c
            let c = (c, properties) ||> List.fold (fun c entry -> Character.addProperty entry c)
            let c = (c, services) ||> List.fold (fun c entry -> Character.addService entry c)
            let c = (c, security) ||> List.fold (fun c entry -> Character.addSecurity entry c)
            let c = if corp then Character.foundMicroCorp c else c
            let c = logRules c table corp
            if total <> 0 then
                let maintenance = CartelState.monthlyMaintenance c.cartel
                Character.log $"Cartel acquisitions: {total} assets, {maintenance} a month in Maintenance" c
            else c
