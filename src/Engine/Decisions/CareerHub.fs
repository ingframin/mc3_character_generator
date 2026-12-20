namespace MC3.Engine.Decisions

open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// CareerHub: routing between career phases, the iconic career and the finish.
/// (Port of career_hub.py.)
///
/// Pickable only: the hub offers picks for the next phase and records the
/// chosen target as its result. Joining the Brotherhood from the hub leads
/// straight into a career phase; that arrives through the CareerHooks
/// brotherhood hooks (Brotherhood.fs, ported separately).
/// </summary>
module CareerHub =

    let TITLE = "Careers"

    let PROMPT =
        "At least two career phases are required (a Primary Career may be " +
        "repeated, or one phase may be an Iconic Career). No more than four " +
        "careers in total, at most one Iconic Career. The first two phases " +
        "are free; opening a third or fourth costs one extra Life point."

    /// The routing options (Python _options). The first two career phases are
    /// free; a third or fourth costs one extra Life point (core p. 50,
    /// clarified by the errata on p. 57), however the phase is reached.
    let private optionsImpl (ctx: DecisionContext) : OptionItem list =
        let character = ctx.character
        let total = List.length character.careers
        let phaseLp = if total >= 2 then 1 else 0
        let out = ResizeArray<OptionItem>()
        if total < 4 then
            out.Add({ id = "career"
                      label = "Take a Primary Career phase"
                      lp = phaseLp
                      action = "pick"
                      note = None })
        if character.iconicCareer.IsNone && total >= 1 && total < 4 then
            out.Add({ id = "iconic"
                      label = "Attempt an Iconic Career"
                      lp = phaseLp
                      action = "pick"
                      note = None })
        if total >= 2 then
            out.Add({ id = "d8"
                      label = "Finish character (Final Customisation)"
                      lp = 0
                      action = "pick"
                      note = None })
        // joining the Brotherhood here leads straight into a career phase
        for option in CareerHooks.careerJoinOption character do
            out.Add({ option with lp = phaseLp })
        List.ofSeq out

    /// Record the chosen target (Python _pick). A Brotherhood joining option
    /// produces its own result (target + join) instead.
    let private pickImpl (ctx: DecisionContext) (optionId: string) : JsonObject =
        match CareerHooks.careerJoinResult optionId with
        | Some join -> join
        | None ->
            let result = JsonObject()
            result.["target"] <- JsonBuild.strNode optionId
            result

    /// Routing only, plus a Brotherhood joining made from this hub.
    let private applyImpl (c: Character) (input: DecisionInput) : Character =
        let c1 = Character.spendLp input.lpSpent TITLE c
        let result = input.result |> Option.defaultValue (JsonObject())
        CareerHooks.applyCareerJoin c1 result

    /// The hub Decision value (Pickable only — it offers picks for the next phase).
    let decision : Decision =
        { Decision.baseDecision "hub" TITLE PROMPT with
            options = Some optionsImpl
            pick = Some pickImpl
            apply = applyImpl
        }
