namespace MC3.Engine.Decisions

open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Decision 3, Whitestar variant (d3_whitestar_social_status.py): its own 2d6
/// status table, where social standing reflects community contribution. One
/// Life point selects any result up to Those Who Govern, two select Those Who
/// Counsel. Every Whitestar character also receives the Tovarich of Whitestar
/// citizen talent; Those Who Govern have their family as an important contact.
///
/// Apply is the core Decision 3 apply plus the citizen talent and the
/// household contact advantage.
/// </summary>
module D3WhitestarSocialStatus =

    let private faction = Some "Whitestar"

    let private prompt =
        "Roll 2d6 on the Whitestar Status Table. One Life point selects " +
        "any result up to and including Those Who Govern; two Life " +
        "points select Those Who Counsel. Your status sets your base " +
        "Earnings Rating."

    let private optionsFor () : OptionItem list =
        D3SocialStatus.rows faction
        |> List.map (fun row ->
            let status = Tables.getString "status" row
            let earnings = Tables.getInt "earnings" row
            { id = status
              label = $"{status} (Earnings {earnings})"
              lp = if status = "Those Who Counsel" then 2 else 1
              action = "pick"
              note = None })

    let private applyWhitestar (c: Character) (input: DecisionInput) : Character =
        let row, c = D3SocialStatus.applyStandard faction c input
        let c = Talents.gain c "Tovarich of Whitestar"
        let c =
            Character.log
                "Citizen talent: Tovarich of Whitestar (Restriction Rating -1 and Cost -1 on Whitestar goods, Cost -2 for your own Stronghold)"
                c
        if D3SocialStatus.getBool "household" row then
            let c = { c with whitestar = { c.whitestar with familyContact = true } }
            Character.log
                "Advantage for Those Who Govern: your family is an important contact, provided you have not been chastised as neglectful or otherwise disgraced. The help depends on their sphere of influence."
                c
        else
            c

    let decision : Decision =
        { D3SocialStatus.decision with
            prompt = prompt
            options = Some (fun _ -> optionsFor ())
            roll = Some (fun ctx -> D3SocialStatus.makeRollResult faction ctx.rng)
            pick = Some (fun _ optionId -> D3SocialStatus.makePickResult faction optionId)
            choices = Some (fun ctx -> D3SocialStatus.specsFor faction ctx.state.result)
            apply = applyWhitestar }
