namespace MC3.Tests

open System
open Xunit
open MC3.Engine
open MC3.Engine.Decisions

/// Smoke tests for the SQLite archive (expanded in the full test port).
module TestArchive =

    [<Fact>]
    let ``archive save get list update delete round-trip`` () =
        Archive.init ()
        let s = Lifepath.create 5 false false false
        let id = Archive.save s (Some "SmokeTestChar") "tag1" "a note"
        Assert.True(id > 0)
        let row = Archive.get id
        Assert.Equal("SmokeTestChar", Tables.getString "name" row)
        Assert.Equal("tag1", Tables.getString "tags" row)
        // list contains it
        let listed = Archive.list ()
        Assert.True(listed.Count > 0)
        // search finds it
        let found = Archive.search "SmokeTestChar" ""
        Assert.True(found.Count > 0)
        // update mirrors into the row
        let updated = Archive.update id (Map.ofList [ "name", "RenamedChar"; "age", "30" ])
        Assert.Equal("RenamedChar", Tables.getString "name" updated)
        Assert.Equal(30, Tables.getInt "age" updated)
        // delete removes it
        Archive.delete id
        TestHelpers.throwsDecision (fun () -> Archive.get id) |> ignore

    [<Fact>]
    let ``archive get missing id raises`` () =
        Archive.init ()
        TestHelpers.throwsDecision (fun () -> Archive.get 999999) |> ignore

    [<Fact>]
    let ``archive stats returns aggregate object`` () =
        Archive.init ()
        let s = Archive.stats ()
        Assert.True(s.ContainsKey("total"))
        Assert.True(s.ContainsKey("by_faction"))
        Assert.True(s.ContainsKey("avg_attributes"))
