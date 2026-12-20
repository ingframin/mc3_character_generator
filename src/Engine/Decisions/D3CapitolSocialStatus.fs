namespace MC3.Engine.Decisions

open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Decision 3, Capitol variant (d3_capitol_social_status.py): its own 2d6
/// status table with a Fame score per status and assets. One Life point picks
/// up to Upper Middle Class, two pick Capitalist Class. All Capitolians are
/// Shareholders (the D2 citizen talent covers this).
///
/// Apply is the core Decision 3 apply plus the status's assets and its
/// starting Fame (set directly, as the Python original assigns the field).
/// </summary>
module D3CapitolSocialStatus =

    let private faction = Some "Capitol"

    let private prompt =
        "Roll 2d6 on the Capitol Social Status Table. One Life point " +
        "selects any result up to Upper Middle Class; two Life points " +
        "select Capitalist Class. Your status sets your starting Fame."

    let private optionsFor () : OptionItem list =
        D3SocialStatus.rows faction
        |> List.map (fun row ->
            let status = Tables.getString "status" row
            let earnings = Tables.getInt "earnings" row
            let assets = Tables.getInt "assets" row
            let fame = Tables.getInt "fame" row
            { id = status
              label = $"{status} (Earnings {earnings}, Assets {assets}, Fame {fame})"
              lp = if status = "Capitalist Class" then 2 else 1
              action = "pick"
              note = None })

    let private applyCapitol (c: Character) (input: DecisionInput) : Character =
        let row, c = D3SocialStatus.applyStandard faction c input
        let status = Tables.getString "status" row
        let assets = Tables.getInt "assets" row
        let c =
            [ 1 .. assets ]
            |> List.fold (fun c _ -> Character.addAssets $"Assets from social status ({status})" c) c
        let fame = Tables.getInt "fame" row
        let c = { c with capitol = { c.capitol with fame = fame } }
        Character.log $"Starting Fame from status: {fame}" c

    let decision : Decision =
        { D3SocialStatus.decision with
            prompt = prompt
            options = Some (fun _ -> optionsFor ())
            roll = Some (fun ctx -> D3SocialStatus.makeRollResult faction ctx.rng)
            pick = Some (fun _ optionId -> D3SocialStatus.makePickResult faction optionId)
            choices = Some (fun ctx -> D3SocialStatus.specsFor faction ctx.state.result)
            apply = applyCapitol }
