namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Decision 4, Imperial variant (d4_imperial_environment.py): the clan already
/// fixed the Social Standing, so the only environment rule left is the player's
/// choice of Urban, Rural or Asteroid lodgings, read off the Imperial Social
/// Standing Table. The choice is free, so the step can be applied without a
/// result (it then takes the first setting, Urban, and says so).
///
/// This variant is Pickable only (not Rollable) and needs no result; it is
/// built from Decision.baseDecision and reuses the readers in D4Environment.
/// </summary>
module D4ImperialEnvironment =

    let private title = "Decision 4: Lodgings"

    let private prompt =
        "The Clan Table replaces Decision 4 as well. Choose whether you " +
        "are lodged in an Urban, a Rural or an Asteroid setting: the " +
        "Imperial Social Standing Table gives your lodgings for your " +
        "Social Standing in the setting you pick."

    /// The lodgings settings, in the Python HOMES order.
    let private homes = [ "Urban"; "Rural"; "Asteroid" ]

    let private optionsFor () : OptionItem list =
        homes
        |> List.map (fun home ->
            { id = home
              label = $"{home} lodgings"
              lp = 0
              action = "pick"
              note = None })

    let private pickImperial (optionId: string) : JsonObject =
        if not (List.contains optionId homes) then
            decisionError $"Unknown lodgings setting: {optionId}"
        let obj = JsonObject()
        obj.["setting"] <- JsonBuild.strNode optionId
        obj

    let private applyImperial (c: Character) (input: DecisionInput) : Character =
        let c = Character.spendLp input.lpSpent title c
        let chosenRaw = input.result |> Option.bind (fun r -> D4Environment.getStringOpt "setting" r)
        let hasChosen =
            match chosenRaw with
            | Some s when not (String.IsNullOrEmpty s) -> true
            | _ -> false
        let setting = if hasChosen then chosenRaw.Value else List.head homes
        let c = { c with environment = Some setting }
        let row =
            match c.socialStatus with
            | None -> None
            | Some status ->
                Tables.statusEquipmentTable (Some "Imperial")
                |> D4Environment.toObjList
                |> List.tryFind (fun r -> Tables.getString "status" r = status)
        match row with
        | None ->
            Character.log $"{setting} lodgings (no Social Standing row)" c
        | Some r ->
            let rentLodgings = D4Environment.asObj r.["Rented Lodgins"]
            let lodgings = Tables.getString setting rentLodgings
            let c = Character.addEquipment $"Lodgings: {lodgings}" c
            let source = if hasChosen then "" else " (default setting: lodgings are chosen)"
            let statusText =
                match c.socialStatus with
                | Some s -> s
                | None -> "None"
            Character.log $"{setting} lodgings at {statusText}: {lodgings}{source}" c

    let decision : Decision =
        { Decision.baseDecision "d4" title prompt with
            needsResult = false
            canRoll = false
            options = Some (fun _ -> optionsFor ())
            roll = Some (fun _ -> decisionError "Imperial lodgings are chosen, not rolled: pick Urban, Rural or Asteroid.")
            pick = Some (fun _ optionId -> pickImperial optionId)
            apply = applyImperial }
