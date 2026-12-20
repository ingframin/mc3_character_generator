namespace MC3.Web

open MC3.Engine
open MC3.Engine.Decisions

/// <summary>
/// The player's posted actions, dispatched onto the lifepath controller.
/// Port of webapp/actions.py.
///
/// Every handler returns (advanced, newState): advanced is true when the step
/// was committed and the lifepath moved on (the caller then redirects), and
/// false when the page should be re-rendered with the new roll, pick or test
/// result. Because the controller is pure, the handlers thread the state
/// through and return the new one.
///
/// Adding an action means adding one case here; the route does not grow.
/// </summary>
module Actions =

    /// The decision context for the current step.
    let private ctxOf (state: LifepathState) : DecisionContext =
        { character = state.character
          state = state.currentState
          rng = state.rng
          initialLp = state.initialLp }

    /// The current decision, or a rule error when the lifepath is finished.
    let private currentDecision (state: LifepathState) : Decision =
        state.currentDecision
        |> Option.defaultWith (fun () -> decisionError "The lifepath is finished")

    /// Run one posted action against the lifepath.
    let dispatch (state: LifepathState) (action: string option)
            (form: FormData) : bool * LifepathState =
        match action with
        | Some "roll" ->
            false, Lifepath.rollCurrent state
        | Some "option" ->
            false, Lifepath.claimOption state (FormData.get "option_id" form)
        | Some "reroll" ->
            false, Lifepath.rerollResult state (FormData.get "reroll_id" form)
        | Some "extra" ->
            false, Lifepath.runExtraAction state (FormData.get "extra_id" form)
        | Some "test" ->
            // The iconic career entry test: failing it ends the step.
            let decision = currentDecision state
            let choices = Forms.choicesFor decision (ctxOf state) form
            let test, state' = Lifepath.runEntryTest state choices
            (not test.passed), state'
        | Some "apply" ->
            let decision = currentDecision state
            let choices, values = Forms.readAnswers decision (ctxOf state) form
            true, Lifepath.applyCurrent state choices values
        | _ ->
            decisionError "Unknown action."
