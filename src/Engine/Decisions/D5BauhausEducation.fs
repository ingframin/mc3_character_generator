namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Decision 5: Education — Bauhaus variant (faction source book).
///
/// Port of d5_bauhaus_education.py. The core education table, but "Grew Up On
/// The Streets" is banned (re-rolled) unless the character is a Thrall.
/// Commoners/Retainers may take Ranged Weapons as an elective to join the
/// Reserves (with kit); nobles may take Command or Ranged Weapons. The Bauhaus
/// Adolescent Event Table applies via the character's event faction (routed by
/// the shared withEventsCore).
///
/// The Python original stashes the character on `self._char` because its
/// `_resolve` does not receive it; here the resolution functions take the
/// DecisionContext directly, so no stash is needed.
/// </summary>
module D5BauhausEducation =

    let prompt =
        "Roll 1d6 on Column A of the Education Table ('Grew Up On The " +
        "Streets' is banned for Bauhausers; Thralls are exempt). One " +
        "Life point picks (or rolls) from Column A or B; two Life points " +
        "pick (or roll) from Column C. Commoners/Retainers may take Ranged " +
        "Weapons as an elective to join the Reserves; nobles may take " +
        "Command or Ranged Weapons. Afterwards roll 2d20 on the Bauhaus " +
        "Adolescent Event Table (one Life point re-rolls)."

    /// The core column resolution with the Bauhaus ban: "Grew Up On The
    /// Streets" is re-rolled unless the character is a Thrall.
    let rec private resolveBauhaus (ctx: DecisionContext) (column: string) (roll: int) : JsonObject =
        let resolved = D5Education.resolveCoreColumn ctx column roll
        let name = Tables.getString "name" resolved
        if name = "Grew Up On The Streets" && ctx.character.socialStatus <> Some "Thrall" then
            resolveBauhaus ctx column (Dice.d6 ctx.rng)
        else
            resolved

    let private roll (ctx: DecisionContext) : JsonObject =
        D5Education.withEventsCore ctx (resolveBauhaus ctx "A" (Dice.d6 ctx.rng))

    let private rollTarget (ctx: DecisionContext) (target: string) : JsonObject =
        D5Education.withEventsCore ctx (resolveBauhaus ctx target (Dice.d6 ctx.rng))

    let private pick (ctx: DecisionContext) (optionId: string) : JsonObject =
        D5Education.pickWith resolveBauhaus ctx optionId

    /// The core options with "Grew Up On The Streets" removed (unless Thrall).
    let private options (ctx: DecisionContext) : OptionItem list =
        let out = D5Education.coreOptions ctx
        if ctx.character.socialStatus = Some "Thrall" then
            out
        else
            out |> List.filter (fun o -> not (o.id.EndsWith("|Grew Up On The Streets")))

    /// The core specs plus the Reserves elective for non-Thralls.
    let private bauhausChoiceSpecs (c: Character) (result: JsonObject option) : ChoiceSpec list =
        let specs = D5Education.coreChoiceSpecs c result
        match result with
        | Some res when c.socialStatus <> Some "Thrall" ->
            let data = D5Education.resultData res
            let already =
                Set.ofList (Tables.getStringList "mandatory skills" data
                            @ Tables.getStringList "elective skills" data)
            let wanted =
                if Character.isNoble c then [ "Command"; "Ranged Weapons" ]
                else [ "Ranged Weapons" ]
            let opts = wanted |> List.filter (fun s -> not (Set.contains s already))
            if List.isEmpty opts then
                specs
            else
                specs @ [
                    { Choices.defaultSpec with
                        name = "reserves_skill"
                        label = "Reserves: take this skill as an elective (joins the Reserves)"
                        kind = ChoiceKind.Select
                        count = Some 1
                        options = opts @ [ "(no Reserves)" ] } ]
        | _ -> specs

    /// Apply: the core apply first, then the Reserves joining (the skill is
    /// trained, recorded on the Bauhaus state, and the kit added for
    /// non-nobles).
    let private apply (c: Character) (input: DecisionInput) : Character =
        let c = D5Education.applyCore bauhausChoiceSpecs input.result D5Education.title c input
        let skill =
            match Map.tryFind "reserves_skill" input.choices with
            | Some (:? JsonValue as v) ->
                match v.TryGetValue<string>() with
                | true, s -> s
                | false, _ -> ""
            | _ -> ""
        if not (String.IsNullOrEmpty skill) && skill <> "(no Reserves)" then
            let _, c = Character.trainSkill skill 1 "E" c
            let c = { c with bauhaus = { c.bauhaus with reserves = Some skill } }
            let c =
                if not (Character.isNoble c) then
                    (c, [ "AG-11 assault rifle (locked in a cabinet at home)"
                          "combat helmet"
                          "bullet-proof vest"
                          "light military shoulder pads" ])
                    ||> List.fold (fun c item -> Character.addEquipment item c)
                else c
            Character.log $"Joined the Reserves ({skill})" c
        else
            c

    /// Decision 5 on the core Education Table under the Bauhaus rules.
    let decision : Decision =
        { Decision.baseDecision "d5" D5Education.title prompt with
            pendingPrompt = D5Education.pendingPrompt
            canRoll = true
            options = Some options
            rerolls = Some D5Education.coreRerolls
            extraActions = Some D5Education.coreExtraActions
            choices = Some (fun ctx -> bauhausChoiceSpecs ctx.character ctx.state.result)
            pendingPick = Some D5Education.pendingPickCore
            pendingOptions = Some D5Education.pendingOptionsCore
            roll = Some roll
            rollTarget = Some rollTarget
            pick = Some pick
            pickPending = Some D5Education.pickPendingCore
            reroll = Some D5Education.coreReroll
            runExtra = Some D5Education.coreRunExtra
            apply = apply }
