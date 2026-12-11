from typing import Optional
import questionary
from rich.console import Console
from rich.markup import escape
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn
from rich.table import Table

from . import utils, db, service
from .itunes_client import search_album, get_artist_albums, get_tracks

console = Console()

def download_album(artist: str, album_name: Optional[str] = None):
    """Orchestrates the entire album download process with interactive navigation and back options."""
    current_artist = artist
    current_album_name = album_name
    cached_artist = None
    cached_albums = None

    while True:
        # Step 1: Resolve Album
        if current_album_name:
            console.print(f"[bold blue]🔍 Searching iTunes API for:[/] {current_artist} - {current_album_name}")
            album_info = search_album(current_artist, current_album_name)
            if not album_info:
                console.print(f"[bold red]❌ Album '{current_album_name}' not found on iTunes.[/]")
                action = questionary.select(
                    "What would you like to do?",
                    choices=[
                        questionary.Choice(title=f"💿 Browse all albums by '{current_artist}'", value="browse_albums"),
                        questionary.Choice(title="👤 Search another artist", value="change_artist"),
                        questionary.Choice(title="❌ Cancel", value="cancel"),
                    ]
                ).ask()
                
                if action == "browse_albums":
                    current_album_name = None
                    continue
                elif action == "change_artist":
                    new_art = questionary.text("Enter artist name:").ask()
                    if not new_art or not new_art.strip():
                        console.print("[yellow]Cancelled.[/]")
                        return
                    current_artist = new_art.strip()
                    current_album_name = None
                    continue
                else:
                    console.print("[bold yellow]Cancelled by user.[/]")
                    return
        else:
            if cached_artist == current_artist and cached_albums is not None:
                albums = cached_albums
            else:
                console.print(f"[bold blue]🔍 Searching albums by artist:[/] {current_artist}")
                albums = get_artist_albums(current_artist)
                if albums:
                    cached_artist = current_artist
                    cached_albums = albums
            if not albums:
                console.print(f"[bold red]❌ No albums found for artist '{current_artist}' on iTunes.[/]")
                action = questionary.select(
                    "What would you like to do?",
                    choices=[
                        questionary.Choice(title="👤 Search another artist", value="change_artist"),
                        questionary.Choice(title="❌ Cancel", value="cancel"),
                    ]
                ).ask()
                if action == "change_artist":
                    new_art = questionary.text("Enter artist name:").ask()
                    if not new_art or not new_art.strip():
                        console.print("[yellow]Cancelled.[/]")
                        return
                    current_artist = new_art.strip()
                    continue
                else:
                    console.print("[bold yellow]Cancelled by user.[/]")
                    return
                
            db.sync_from_disk()
            choices = []
            for alb in albums:
                year_str = f", {alb.year}" if alb.year else ""
                status = db.get_album_download_status(alb.collection_id, alb.track_count, artist=alb.artist, album=alb.album)
                if status["is_complete"]:
                    badge = " [✓ Downloaded]"
                elif status["downloaded_count"] > 0:
                    badge = f" [{status['downloaded_count']}/{alb.track_count} downloaded]"
                else:
                    badge = ""
                label = f"{alb.album} ({alb.track_count} tracks{year_str}){badge}"
                choices.append(questionary.Choice(title=label, value=alb))
                
            choices.append(questionary.Separator())
            choices.append(questionary.Choice(title="👤 Search another artist", value="__CHANGE_ARTIST__"))
            choices.append(questionary.Choice(title="🏠 Back to Home / Exit", value="__CANCEL__"))
            
            console.print()
            selected = questionary.select(
                f"Select an album by {current_artist} (Use arrow keys to move, Enter to confirm):",
                choices=choices
            ).ask()
            
            if not selected:
                console.print("[bold yellow]Download cancelled.[/]")
                return
            elif selected == "__CANCEL__":
                return
            elif selected == "__CHANGE_ARTIST__":
                new_art = questionary.text("Enter artist name:").ask()
                if not new_art or not new_art.strip():
                    console.print("[yellow]Cancelled.[/]")
                    return
                current_artist = new_art.strip()
                current_album_name = None
                continue
                
            album_info = selected

        # Step 2: Tracklist & Setup Directories
        console.print(f"[bold green]📀 Selected album:[/] {album_info.album} by {album_info.artist} ({album_info.track_count} tracks)")
        
        album_dir = service.album_dir_for(album_info)
        
        tracks = get_tracks(album_info.collection_id)
        if not tracks:
            console.print(f"[bold red]❌ Could not retrieve tracklist for '{album_info.album}'.[/]")
            action = questionary.select(
                "What would you like to do?",
                choices=[
                    questionary.Choice(title=f"💿 Choose another album by '{current_artist}'", value="choose_album"),
                    questionary.Choice(title="👤 Search another artist", value="change_artist"),
                    questionary.Choice(title="❌ Cancel", value="cancel"),
                ]
            ).ask()
            if action == "choose_album":
                current_album_name = None
                continue
            elif action == "change_artist":
                new_art = questionary.text("Enter artist name:").ask()
                if not new_art or not new_art.strip():
                    console.print("[yellow]Cancelled.[/]")
                    return
                current_artist = new_art.strip()
                current_album_name = None
                continue
            else:
                console.print("[bold yellow]Cancelled by user.[/]")
                return
            
        console.print("[dim]Preparing album folder and cover art...[/]")
        layout = service.prepare_album(album_info, tracks)
        track_path = layout.path_for
        track_label = layout.label_for

        # Step 3: Track Selection & Confirmation Loop
        exit_to_outer = False
        while True:
            db.sync_from_disk()
            downloaded_tracks = db.get_downloaded_track_keys(album_info.collection_id)
            existing_elsewhere = db.find_tracks_in_other_albums(
                artist=album_info.artist,
                tracks=tracks,
                exclude_collection_id=album_info.collection_id,
                exclude_album=album_info.album,
            )
            choices = []
            total_album_ms = 0
            cross_album_count = 0
            for t in tracks:
                total_album_ms += t.duration_ms
                est_size = utils.calculate_estimated_size(t.duration_ms)
                duration_fmt = utils.format_duration(t.duration_ms)
                
                # Check if already downloaded on disk or db
                track_key = (t.disc_number, t.track_number)
                is_downloaded = (track_key in downloaded_tracks) or track_path(t).exists()
                other_albums = existing_elsewhere.get(track_key, [])
                
                if is_downloaded:
                    badge = " [✓ Downloaded]"
                    should_check = False
                elif other_albums:
                    cross_album_count += 1
                    albums_str = ", ".join(other_albums[:2])
                    if len(other_albums) > 2:
                        albums_str += f" (+{len(other_albums) - 2})"
                    badge = f" [⚡ Already in: {albums_str}]"
                    should_check = False
                else:
                    badge = ""
                    should_check = True
                
                label = f"{track_label(t)}. {t.title} ({duration_fmt}, {est_size}){badge}"
                choices.append(questionary.Choice(title=label, value=t, checked=should_check))
            
            total_album_size = utils.calculate_estimated_size(total_album_ms)
            console.print(f"Total Album Estimated Size: [bold yellow]{total_album_size}[/]")
            if cross_album_count > 0:
                console.print(f"[yellow]ℹ️  {cross_album_count} track(s) already exist in other album(s) and were auto-unchecked.[/]")
            console.print()
            
            selected_tracks = questionary.checkbox(
                "Select the tracks you want to download (Space to select/deselect, Enter to confirm):",
                choices=choices
            ).ask()
            
            if selected_tracks is None:
                console.print("[bold yellow]Download cancelled.[/]")
                return
                
            if not selected_tracks:
                console.print("[bold yellow]⚠️ No tracks selected.[/]")
                action_empty = questionary.select(
                    "What would you like to do?",
                    choices=[
                        questionary.Choice(title="✏️  Reselect Tracks", value="reselect"),
                        questionary.Choice(title="💿 Choose Another Album", value="change_album"),
                        questionary.Choice(title="👤 Search Another Artist", value="change_artist"),
                        questionary.Choice(title="❌ Cancel", value="cancel")
                    ]
                ).ask()
                
                if action_empty == "reselect":
                    continue
                elif action_empty == "change_album":
                    current_album_name = None
                    exit_to_outer = True
                    break
                elif action_empty == "change_artist":
                    new_art = questionary.text("Enter artist name:").ask()
                    if not new_art or not new_art.strip():
                        console.print("[yellow]Cancelled.[/]")
                        return
                    current_artist = new_art.strip()
                    current_album_name = None
                    exit_to_outer = True
                    break
                else:
                    console.print("[bold yellow]Cancelled by user.[/]")
                    return
                    
            # Show summary table
            console.print()
            table = Table(show_header=True, header_style="bold magenta")
            table.add_column("#", style="dim", width=3)
            table.add_column("Title")
            table.add_column("Duration", justify="right")
            table.add_column("Est. Size", justify="right", style="cyan")
            
            total_ms = 0
            for t in selected_tracks:
                total_ms += t.duration_ms
                table.add_row(
                    track_label(t),
                    t.title, 
                    utils.format_duration(t.duration_ms),
                    utils.calculate_estimated_size(t.duration_ms)
                )
                
            console.print(table)
            total_size = utils.calculate_estimated_size(total_ms)
            console.print(f"Total Selected Estimated Size: [bold yellow]{total_size}[/]")
            console.print(f"Output directory: [bold cyan]{album_dir}[/]\n")
            
            # Step 4: Interactive Confirmation with Back / Reselect options
            action = questionary.select(
                "Confirm download action:",
                choices=[
                    questionary.Choice(title="🚀 Start Download", value="start"),
                    questionary.Choice(title="✏️  Reselect Tracks (Checkbox)", value="reselect"),
                    questionary.Choice(title="💿 Choose Another Album", value="change_album"),
                    questionary.Choice(title="👤 Search Another Artist", value="change_artist"),
                    questionary.Choice(title="❌ Cancel", value="cancel"),
                ]
            ).ask()
            
            if action == "reselect":
                continue
            elif action == "change_album":
                current_album_name = None
                exit_to_outer = True
                break
            elif action == "change_artist":
                new_art = questionary.text("Enter artist name:").ask()
                if not new_art or not new_art.strip():
                    console.print("[yellow]Cancelled.[/]")
                    return
                current_artist = new_art.strip()
                current_album_name = None
                exit_to_outer = True
                break
            elif action == "cancel" or not action:
                console.print("[bold yellow]Download cancelled by user.[/]")
                return
            elif action == "start":
                console.print()
                # Run download engine
                success_count = 0
                with Progress(
                    SpinnerColumn(),
                    TextColumn("[progress.description]{task.description}"),
                    BarColumn(),
                    TaskProgressColumn(),
                    console=console
                ) as progress:
                    album_task = progress.add_task("[bold green]Overall Progress...", total=len(selected_tracks))
                    track_task = progress.add_task("[cyan]Preparing...", total=100)
                    
                    stage_view = {
                        "skipped": (100, "[dim green]Skipping:[/]", "[dim green]✓ Skipped (exists):[/]"),
                        "searching": (10, "[cyan]Searching YT:[/]", None),
                        "downloading": (40, "[yellow]Downloading:[/]", None),
                        "lyrics": (75, "[magenta]Fetching lyrics:[/]", None),
                        "tagging": (90, "[blue]Embedding tags:[/]", None),
                        "done": (100, "[green]Completed:[/]", "[green]✓ Completed:[/]"),
                        "not_found": (100, "[red]Not found:[/]", "[red]❌ Not found on YT:[/]"),
                        "failed": (100, "[red]Failed:[/]", "[red]❌ Download failed:[/]"),
                    }
                    for track in selected_tracks:
                        track_desc = f"{track_label(track)}. {track.title}"

                        def on_stage(stage: str, detail: Optional[str] = None, track_desc: str = track_desc) -> None:
                            completed, prefix, line = stage_view[stage]
                            progress.update(track_task, completed=completed, description=f"{prefix} {track_desc}")
                            if line:
                                progress.console.print(f"{line} {track_desc}")
                            if detail:
                                progress.console.print(f"   [dim]{escape(detail)}[/]")

                        outcome = service.download_track(layout, track, on_stage)
                        if outcome in ("done", "skipped"):
                            success_count += 1
                        progress.advance(album_task)

                console.print(f"\n[bold green]✅ Download complete! Downloaded {success_count}/{len(selected_tracks)} tracks.[/]")
                console.print(f"Check your files at: [bold cyan]{album_dir}[/]\n")
                current_album_name = None
                exit_to_outer = True
                break

        if exit_to_outer:
            continue
