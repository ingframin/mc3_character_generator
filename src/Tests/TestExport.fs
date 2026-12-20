namespace MC3.Tests

open System.Text.Json.Nodes
open Xunit
open MC3.Engine

/// <summary>
/// The character export: one key per state field, and no state may be lost
/// (port of test_export.py).
///
/// Character.to_dict() used to flatten nine state dicts into one namespace, so
/// `criminal_record` (Capitol, Imperial) and `rank` (Brotherhood, Heretic)
/// overwrote each other and the archive/export silently recorded only the last
/// one. The F# port renames the colliding keys (imperial_criminal_record,
/// heretic_rank, imperial_clan) and Character.toDict refuses a duplicate key
/// outright rather than letting one faction overwrite another. These tests pin
/// the survivors and the general contract.
/// </summary>
module TestExport =

    let private fresh () : Character = Character.defaultCharacter

    let private getBool (key: string) (row: JsonObject) : bool =
        match row.[key] with
        | :? JsonValue as v ->
            match v.TryGetValue<bool>() with
            | true, b -> b
            | false, _ -> false
        | _ -> false

    let private jobj (pairs: (string * JsonNode) list) : JsonObject =
        let o = JsonObject()
        for (k, v) in pairs do
            o.[k] <- v
        o

    let private intNode (n: int) : JsonNode = JsonValue.Create(n)
    let private strNode (s: string) : JsonNode = JsonValue.Create(s)

    // ------------------------------------------------------------------
    // The general contract
    // ------------------------------------------------------------------

    [<Fact>]
    let ``every state field is exported once`` () =
        // toDict refuses a duplicate key (failwith), so a returned object
        // already proves no faction overwrote another; here we check each of
        // the nine states and the core fields actually contributes its keys.
        let d = Character.toDict (fresh ())
        let representative =
            [ // core fields
              "name"; "life_points"; "attributes"; "skills"; "careers"; "age"
              // one key per faction state
              "persecuted_reasons" // Mishima
              "fame" // Capitol
              "promotions" // Bauhaus
              "employee_type" // Cybertronic
              "whitestar_commendations" // Whitestar
              "vows" // Brotherhood
              "gifts" // Heretic
              "cartel_maintenance" // Cartel
              "imperial_clan" ] // Imperial
        for key in representative do
            Assert.True(d.ContainsKey(key), $"export missing key '{key}'")

    [<Fact>]
    let ``both criminal records survive`` () =
        let c = fresh () |> Character.gainCriminalRecord |> Character.gainCriminalRecordImperial
        let d = Character.toDict c
        Assert.True(getBool "criminal_record" d)
        Assert.True(getBool "imperial_criminal_record" d)

    [<Fact>]
    let ``both ranks survive`` () =
        let c0 = fresh ()
        let c =
            { c0 with
                brotherhood = { c0.brotherhood with rank = Some "Apprentice" }
                heretic = { c0.heretic with rank = 2 } }
        let d = Character.toDict c
        Assert.Equal("Apprentice", TestHelpers.getStr "rank" d)
        Assert.Equal(2, TestHelpers.getInt "heretic_rank" d)

    [<Fact>]
    let ``clan is exported next to the imperial copy`` () =
        let c = fresh () |> Character.setClan "Von Hölle" "House" true
        let d = Character.toDict c
        Assert.Equal("Von Hölle", TestHelpers.getStr "clan" d)
        Assert.Equal("Von Hölle", TestHelpers.getStr "imperial_clan" d)
        Assert.Equal("House", TestHelpers.getStr "family" d)

    [<Fact>]
    let ``journal is not exported`` () =
        let c = fresh () |> Character.addPersecution "a samurai enemy"
        Assert.NotEmpty(c.background)
        let d = Character.toDict c
        Assert.False(d.ContainsKey("journal"))
        Assert.False(d.ContainsKey("mishima_journal"))

    [<Fact>]
    let ``exported values are copies`` () =
        let c = fresh () |> Character.addPersecution "a samurai enemy"
        let d1 = Character.toDict c
        // mutating one export must not reach the character or a fresh export
        d1.["persecuted_reasons"].AsArray().Add(strNode "not saved") |> ignore
        let d2 = Character.toDict c
        Assert.Equal(1, d2.["persecuted_reasons"].AsArray().Count)
        Assert.Equal<string list>([ "a samurai enemy" ], c.mishima.persecutedReasons)

    [<Fact>]
    let ``cartel maintenance is derived`` () =
        let c =
            fresh ()
            |> Character.addProperty (jobj [ "type", strNode "Hab"; "cost", intNode 3; "maintenance", intNode 2 ])
            |> Character.addService (jobj [ "profession", strNode "Guard"; "cost", intNode 2; "maintenance", intNode 1 ])
        Assert.Equal(3, TestHelpers.getInt "cartel_maintenance" (Character.toDict c))
