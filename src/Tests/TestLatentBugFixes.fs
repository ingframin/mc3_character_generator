namespace MC3.Tests

open System
open System.Text.Json.Nodes
open Xunit
open MC3.Engine
open MC3.Engine.Decisions

/// Regression tests for the two latent bugs found during the F# port and
/// fixed in both the F# and Python implementations.
module TestLatentBugFixes =

    /// Build a DecisionContext for a decision with a given result.
    let private makeCtx (c: Character) (result: JsonObject option) : DecisionContext =
        { character = c
          state = { DecisionState.initial with result = result }
          rng = Random(0)
          initialLp = 5 }

    // ------------------------------------------------------------------
    // Bug 1: Mishima caste-switch item validation
    // ------------------------------------------------------------------

    [<Fact>]
    let ``Mishima choices offer union of all alternatives items when caste choice exists`` () =
        // Simulate a roll of 6-8 that produces alternatives
        let c = Character.defaultCharacter
        let result = JsonObject()
        result.["roll"] <- JsonValue.Create(7) :> JsonNode
        result.["status"] <- JsonValue.Create("Commoner: Guildsman") :> JsonNode
        result.["alternatives"] <- JsonBuild.strListNode ["Commoner: Guildsman"; "Samurai: Ronin/Life"]

        let ctx = makeCtx c (Some result)
        let specs = D3MishimaSocialStatus.decision.choices |> Option.get |> fun f -> f ctx

        // The item spec should exist and contain items from BOTH alternatives
        let itemSpec = specs |> List.tryFind (fun s -> s.name = "item")
        Assert.True(itemSpec.IsSome, "Item spec should be present")
        let items = itemSpec.Value.options
        // Guildsman and Ronin/Life have disjoint item lists; the union should
        // have more items than either individual list
        let guildsmanItems =
            Tables.getStringList "Items of Interest"
                (D3SocialStatus.equipmentRow (Some "Mishima") "Commoner: Guildsman")
        let roninItems =
            Tables.getStringList "Items of Interest"
                (D3SocialStatus.equipmentRow (Some "Mishima") "Samurai: Ronin/Life")
        // The union should contain all items from both lists
        for item in guildsmanItems do
            Assert.Contains(item, items)
        for item in roninItems do
            Assert.Contains(item, items)

    [<Fact>]
    let ``Mishima choices without alternatives use the primary status items`` () =
        let c = Character.defaultCharacter
        let result = JsonObject()
        result.["roll"] <- JsonValue.Create(2) :> JsonNode
        result.["status"] <- JsonValue.Create("Commoner: Faceless") :> JsonNode

        let ctx = makeCtx c (Some result)
        let specs = D3MishimaSocialStatus.decision.choices |> Option.get |> fun f -> f ctx

        let itemSpec = specs |> List.tryFind (fun s -> s.name = "item")
        Assert.True(itemSpec.IsSome)
        let expectedItems =
            Tables.getStringList "Items of Interest"
                (D3SocialStatus.equipmentRow (Some "Mishima") "Commoner: Faceless")
        Assert.Equal<string list>(expectedItems, itemSpec.Value.options)

    // ------------------------------------------------------------------
    // Bug 2: Bauhaus standard-Nobility house extras
    // ------------------------------------------------------------------

    [<Fact>]
    let ``Bauhaus standard Nobility benefits skips house extras`` () =
        // Build a result for a Nobility character with a rolled house
        let c = Character.defaultCharacter
        let result = JsonObject()
        result.["roll"] <- JsonValue.Create(11) :> JsonNode
        result.["status"] <- JsonValue.Create("Nobility") :> JsonNode
        result.["house"] <- JsonValue.Create("House Varayoch") :> JsonNode
        result.["house_roll"] <- JsonValue.Create(5) :> JsonNode
        result.["house_options"] <- JsonBuild.strListNode ["House Varayoch"; "House deBres"; "(standard Nobility benefits)"]
        // Minimal data row
        let dataRow = JsonObject()
        dataRow.["status"] <- JsonValue.Create("Nobility") :> JsonNode
        dataRow.["earnings"] <- JsonValue.Create(4) :> JsonNode
        dataRow.["Attribute Bonus"] <- JsonBuild.strListNode []
        dataRow.["skills"] <- JsonBuild.strListNode []
        result.["data"] <- dataRow

        // Simulate choosing "(standard Nobility benefits)"
        let choices = Map.ofList [
            "noble_house", ChoiceAnswer.Text "(standard Nobility benefits)"
            "item", ChoiceAnswer.Text "family portrait"
        ]
        let choiceNodes =
            choices
            |> Map.map (fun _ answer ->
                match answer with
                | ChoiceAnswer.Text s -> JsonValue.Create(s) :> JsonNode
                | ChoiceAnswer.Number n -> JsonValue.Create(n) :> JsonNode
                | ChoiceAnswer.Multi ss -> JsonBuild.strListNode ss :> JsonNode)

        let input =
            { result = Some result
              choices = choiceNodes
              lpSpent = 0
              values = None }

        let c' = D3BauhausSocialStatus.decision.apply c input

        // The house extras should NOT be applied: no nobleHouse set, no
        // house talent, no house earnings delta, no house assets
        Assert.True(c'.bauhaus.nobleHouse.IsNone,
            "nobleHouse should NOT be set when standard benefits are chosen")
        // The background should NOT contain a "Noble House:" log line
        let hasHouseLog =
            c'.background
            |> List.exists (fun line -> line.Contains("Noble House:"))
        Assert.False(hasHouseLog,
            "No 'Noble House:' log line should appear when standard benefits are chosen")
