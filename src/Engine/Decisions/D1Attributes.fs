namespace MC3.Engine.Decisions

open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Decision 1: Starting attributes (d1_attributes.py).
///
/// Answered, not rolled: the player lowers attributes to 4 and/or spends Life
/// points to raise them (none above 6). Because apply is a pure function of
/// the recorded input and needs the starting Life points (for the attribute
/// total cap and the Life points left over), the decision is built per
/// character with <see cref="create"/> closing over initialLp — the Python
/// original takes initial_lp as a constructor argument. The attribute values
/// themselves arrive in DecisionInput.values (the Python record stored them
/// under result["values"]; both are read here).
/// </summary>
module D1Attributes =

    let private title = "Decision 1: Starting Attributes"

    let private prompt =
        "All attributes start at 5. Lower attributes (to 4) to raise others, " +
        "and/or spend Life points to raise attributes (no attribute above 6)."

    /// The highest attribute total the Life points allow.
    let private maxTotal (initialLp: int) : int = 40 + initialLp

    /// Life points left after an attribute total (one per point above 40).
    let private lifePointsFor (initialLp: int) (total: int) : int =
        initialLp - (total - 40)

    /// The attribute values of the recorded input: DecisionInput.values, or
    /// the Python record shape result["values"] when the field is absent.
    let private readValues (input: DecisionInput) : Map<string, int> =
        match input.values with
        | Some values -> values
        | None ->
            match input.result with
            | Some result ->
                match result.["values"] with
                | :? JsonObject as obj ->
                    obj
                    |> Seq.map (fun kvp ->
                        match kvp.Value with
                        | :? JsonValue as v ->
                            match v.TryGetValue<int>() with
                            | true, i -> kvp.Key, i
                            | false, _ -> decisionError $"{kvp.Key} must be between 4 and 6"
                        | _ -> decisionError $"{kvp.Key} must be between 4 and 6")
                    |> Map.ofSeq
                | _ -> Map.empty
            | None -> Map.empty

    let private applyAttributes (initialLp: int) (c: Character) (input: DecisionInput) : Character =
        let values = readValues input
        let expected = c.attributes |> Map.toList |> List.map fst |> Set.ofList
        let actual = values |> Map.toList |> List.map fst |> Set.ofList
        if expected <> actual then
            decisionError "A value for every attribute is required"
        values
        |> Map.iter (fun name v ->
            if v < 4 || v > 6 then
                decisionError $"{name} must be between 4 and 6")
        let total = values |> Map.toList |> List.sumBy snd
        let cap = maxTotal initialLp
        if total < 40 || total > cap then
            decisionError $"The attribute total must be between 40 and {cap} (one Life point per point above 40)"
        // character.attributes.update(values): the keys were validated equal,
        // so this replaces every attribute's value.
        let attributes = (c.attributes, values) ||> Map.fold (fun acc name v -> Map.add name v acc)
        { c with
            attributes = attributes
            lifePoints = lifePointsFor initialLp total }

    /// Build Decision 1 for a character starting with initialLp Life points.
    let create (initialLp: int) : Decision =
        { Decision.baseDecision "d1" title prompt with
            needsResult = false
            answersAttributes = true
            apply = applyAttributes initialLp }
