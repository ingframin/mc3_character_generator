namespace MC3.Engine

open System

/// <summary>
/// The rule error shared by the model, the rules engine and the frontend.
/// A leaf module on purpose: the model may raise a rule error without
/// depending on the decisions package, and the UI may catch one without
/// knowing which decision raised it.
/// </summary>
type RuleError =
    /// Rule violation; the message is shown to the player.
    | DecisionError of string
    /// The one wording for "you cannot afford this".
    | NotEnoughLifePoints of available: int * reason: string

    member this.Message =
        match this with
        | DecisionError msg -> msg
        | NotEnoughLifePoints (available, reason) ->
            $"Not enough Life points ({available} left) for {reason}"

/// Raised when a rule is violated. Carries a RuleError.
type DecisionException(error: RuleError) =
    inherit Exception(error.Message)
    member _.Error = error

/// Helper functions for raising rule errors.
[<AutoOpen>]
module ErrorHelpers =
    /// Convenience: raise a DecisionError with a message.
    let decisionError msg = DecisionError msg |> DecisionException |> raise

    /// Convenience: raise NotEnoughLifePoints.
    let notEnoughLifePoints available reason =
        NotEnoughLifePoints (available, reason) |> DecisionException |> raise
