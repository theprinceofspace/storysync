# StorySync

Keep [Chaptarr](https://github.com/Chaptarr/chaptarr) in step with your [StoryGraph](https://app.thestorygraph.com) shelves.

- **To Read:** each book is added to Chaptarr (author included) or monitored if it's already there, as an audiobook, an ebook or both, and Chaptarr starts searching for it right away
- **Read:** the book is unmonitored in Chaptarr, unless someone else in the house still has it on their To Read shelf
- **Everyone in the house:** add a StoryGraph account for each reader
- Set up entirely on a web page, which also shows what changed and any books it couldn't match

![StorySync status page](docs/status-page.png)

Chaptarr has built-in lists for Goodreads and Hardcover, but not StoryGraph. StorySync fills that gap, and also handles the other direction: unmonitoring what's been read.

## How it works

StoryGraph has no API, so StorySync reads each reader's To Read and Read shelf pages with a headless browser, a few times a day. A profile link is all it needs. StoryGraph sign-in details are an optional fallback, only for profiles that StoryGraph won't show without signing in.

It then finds each book through Chaptarr's API with Chaptarr's own book search, matching on title **and** author while ignoring differences like subtitles, series names, "The" and punctuation. New books are added using your default Chaptarr root folder and profiles for each format, so there's nothing to configure there. StorySync never touches Chaptarr's database.

If a reader's shelves can't be read on a run, their books are skipped and nothing is unmonitored until it works again.

## Install

You need Docker, Chaptarr, and a StoryGraph account.

```sh
mkdir storysync && cd storysync
curl -L https://github.com/theprinceofspace/storysync/archive/refs/heads/main.tar.gz | tar xz --strip-components=1
docker compose up -d --build
```

Then open `http://your-server:8790` and:

1. **Create a password** for the StorySync page. It holds sign-in details, so it's protected.
2. **Add a reader:** a name and their StoryGraph profile link, like `app.thestorygraph.com/profile/yourname`. Add one for each person in the house who uses StoryGraph. That's usually all. StoryGraph sign-in details are tucked under "StoryGraph sign-in" and only needed if StorySync tells you so.
3. **Connect Chaptarr:** its address (like `http://192.168.1.20:8789`) and API key, from Chaptarr's Settings, General. Use **Test connection** to check it.

The first sync starts as soon as everything is filled in.

Prefer a config file? Everything can also be set in a `.env` file instead. See `.env.example`. Values saved on the web page take priority.

## Settings

On the web page you can choose:

- **Audiobooks / Ebooks:** which formats to add for To Read books. Tick both if you keep both, or just one
- **Search right away:** start Chaptarr's search as soon as a book is added or monitored
- **Unmonitor books that have been read:** skipped for any book still on another reader's To Read shelf
- **How often to sync** (every 6 hours by default)

To try it without changing anything, tick **Dry run**: StorySync shows what it would change without touching Chaptarr. Untick it when the matches look right. If one reader's StoryGraph can't be read on a run, the others' books are still added, but nothing is unmonitored until every shelf can be read again.

## Books it couldn't match

Some books won't be found in Chaptarr's search, often small-press titles or editions with very different names. They're listed on the status page and retried once a day. You can always add them in Chaptarr by hand.

## Good to know

- **Use it for your own household's shelves.** StorySync reads them slowly, like a person checking their lists a few times a day. StoryGraph has no API and its terms don't cover automated access either way, so use it at your own discretion. If StoryGraph ever shows a bot check, StorySync stops for that run instead of trying to get around it.
- **Sign-in details stay on your server**, in the `data` folder, readable only by StorySync. Saved passwords and keys are never shown on the page again. If a reader does need to sign in, StorySync keeps that reader's StoryGraph session so it doesn't sign in every time.
- **Keep the page on your home network.** It has its own password, but there's no reason to put it on the internet.
- If StoryGraph changes its page layout, shelf reading may break until StorySync is updated. Please open an issue if that happens.

## How this was built

I wrote the first version of this as a personal script with help from Claude, an AI assistant, but it never worked reliably. This public version was rebuilt with Claude from the ground up, using Chaptarr's published API. Details are in [ai-declaration.md](ai-declaration.md).

If something breaks, please [open an issue](https://github.com/theprinceofspace/storysync/issues).

## License

MIT
