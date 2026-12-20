namespace MC3.Engine.Decisions

open System.Text.Json.Nodes
open MC3.Engine

// FS0040: `decision` builds a recursive record so `pick`/`apply` dispatch
// through `self` (the Python virtual methods). `self` is only read inside the
// deferred closures, which run after construction, so the delayed-reference
// initialization check never triggers.
#nowarn "40"

/// <summary>
/// D6ImperialCareer. (Port of d6_imperial_career.py.)
///
/// Imperial variant (faction source book): the clan's Family Business may be
/// taken instead of the rolled career in any phase, and entering the Unemployed
/// career costs an Imperial one Social Standing (living on the Dole). The
/// Military and Academic careers are expanded by the Imperial sub-tables, which
/// CareerVariants applies to whatever was rolled.
/// </summary>
module D6ImperialCareer =

    /// The Imperial Social Standing ladder ("Social Standing 0" .. "6").
    /// Status.fs keeps its imperialLadder private, so the ladder is rebuilt
    /// here from the same names Status.imperialRank uses.
    let private imperialLadder : string list =
        [ 0 .. 6 ] |> List.map (fun r -> $"Social Standing {r}")

    let private optionsImpl (phase: int) (ctx: DecisionContext) : OptionItem list =
        let character = ctx.character
        let out = ResizeArray<OptionItem>(D6Career.optionsImpl phase ctx)
        match Tables.imperialClan character.imperial.clan with
        | None -> List.ofSeq out
        | Some entry ->
            let clanName = Tables.getString "clan" entry
            let seen = out |> Seq.map (fun o -> o.id) |> Set.ofSeq
            for name in Tables.getStringList "family_business" entry do
                let optionId = $"family|{name}"
                if not (Set.contains optionId seen) then
                    out.Add({ id = optionId
                              label = $"{name} (family business of Clan {clanName})"
                              lp = 0
                              action = "pick"
                              note = None })
            List.ofSeq out

    let private pickImpl (self: Decision) (phase: int) (ctx: DecisionContext) (optionId: string) : JsonObject =
        if optionId.StartsWith("family|") then
            let name = CareerTables.afterFirstPipe optionId
            let flags = JsonObject()
            flags.["family_business"] <- JsonBuild.boolNode true
            D6Career.pickNamedImpl phase ctx name flags
        else
            D6Career.pickImpl self phase ctx optionId

    let private applyImpl (self: Decision) (phase: int) (c: Character) (input: DecisionInput) : Character =
        let c1 = D6Career.applyImpl self phase c input
        let result =
            input.result |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
        let c2 =
            if CareerTables.flag "family_business" result then
                let career = CareerTables.tryGetString "career" result |> Option.defaultValue ""
                Character.log $"Entered your clan's family business: {career}" c1
            else
                c1
        if (CareerTables.tryGetString "career" result) <> Some "Unemployed" then
            c2
        else
            let before = c2.socialStatus
            let c3 =
                match Status.shifted before imperialLadder -1 with
                | Some demoted -> Character.setStatus demoted c2
                | None -> c2
            let beforeText = before |> Option.defaultValue "None"
            let afterText = c3.socialStatus |> Option.defaultValue "None"
            Character.log $"Unemployed: the Dole costs one Social Standing ({beforeText} -> {afterText})" c3

    let decision (phase: int) : Decision =
        let baseD = D6Career.decision phase
        let rec self = {
            baseD with
                options = Some (optionsImpl phase)
                pick = Some (fun ctx optionId -> pickImpl self phase ctx optionId)
                apply = (fun c input -> applyImpl self phase c input)
        }
        self
