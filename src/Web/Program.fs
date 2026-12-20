namespace MC3.Web

open System
open System.IO
open Giraffe
open Microsoft.AspNetCore.Builder
open Microsoft.Extensions.DependencyInjection
open Microsoft.Extensions.FileProviders

/// <summary>
/// The web application entry point. Port of flapp.py / webapp/app.py startup.
///
/// createWebApp builds the ASP.NET Core application hosting the Giraffe routes;
/// the desktop shell reuses it to serve the same app inside a Photino window.
/// Running this project directly starts a standalone Kestrel server.
/// </summary>
module Program =

    /// Build the ASP.NET Core web application hosting the Giraffe routes.
    /// desktopMode adds the Close button and the /close route (desktop shell).
    let createWebApp (args: string[]) (desktopMode: bool) : WebApplication =
        let builder = WebApplication.CreateBuilder(args)
        builder.Services.AddGiraffe() |> ignore
        let app = builder.Build()
        // serve the static assets (style.css, htmx.min.js, logos) from the
        // assets folder copied next to the executable
        let assetsPath = Path.Combine(AppContext.BaseDirectory, "assets")
        if Directory.Exists(assetsPath) then
            app.UseStaticFiles(
                StaticFileOptions(
                    FileProvider = PhysicalFileProvider(assetsPath),
                    RequestPath = "/assets"))
            |> ignore
        app.UseGiraffe(Routes.webApp desktopMode) |> ignore
        app

    [<EntryPoint>]
    let main args =
        let app = createWebApp args false
        app.Run()
        0
