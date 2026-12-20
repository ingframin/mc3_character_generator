namespace MC3.Engine.Decisions

open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// D7IconicFail: records the Life points lost on a failed iconic entry test.
/// (Port of d7_iconic_fail.py.)
///
/// When the Decision 7 entry test fails, the controller routes here instead of
/// applying the iconic career: the Life points spent on the test are lost and
/// the character enters a Primary Career instead. The step is applied directly
/// by the controller (Lifepath.commit_iconic_fail) with a result carrying
/// "lp_spent", "test" and "career".
/// </summary>
module D7IconicFail =

    /// The player-facing message for a failed iconic entry test.
    ///
    /// Built from the recorded result so replay and undo reproduce the same
    /// wording: the career, the test roll and what happens next.
    let failNotice (result: JsonObject) : string =
        let career =
            match result.["career"] with
            | :? JsonValue as v ->
                match v.TryGetValue<string>() with
                | true, s when s <> "" -> s
                | _ -> "the Iconic Career"
            | _ -> "the Iconic Career"
        let test =
            match result.["test"] with
            | :? JsonObject as t when t.Count > 0 -> Some t
            | _ -> None
        let lpSpent = Tables.getInt "lp_spent" result
        let detail =
            match test with
            | Some t ->
                let skill = Tables.getString "skill" t
                let tn = Tables.getInt "tn" t
                let difficulty = Tables.getInt "difficulty" t
                // Python renders the dice list as [1, 2, 3]
                let dice = CareerTables.pyNodeText t.["dice"]
                let successes = Tables.getInt "successes" t
                $"{skill} TN {tn} against D{difficulty}: rolled {dice}, {successes} successes"
            | None -> "the entry test"
        let message =
            $"Failed the entry test for {career} ({detail}). You enter a Primary Career instead"
        if lpSpent <> 0 then
            message + $"; the {lpSpent} Life point(s) spent on the test are lost."
        else
            message + "."

    /// Apply the failed entry test: charge the Life points spent on the test
    /// and log the notice. Pure.
    let apply (c: Character) (input: DecisionInput) : Character =
        let result =
            input.result
            |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
        let lpSpent = Tables.getInt "lp_spent" result
        let c = Character.spendLp lpSpent "failed iconic entry test" c
        Character.log (failNotice result) c

    /// The Decision value for the failed-entry-test step.
    let decision : Decision =
        { Decision.baseDecision "iconic_fail" "Iconic Career: failed entry test" "" with
            apply = apply }
