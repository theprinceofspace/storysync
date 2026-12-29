# StorySync

Keep [Chaptarr](https://github.com/Chaptarr/chaptarr) in step with your [StoryGraph](https://app.thestorygraph.com) shelves.

- **To Read:** each book is added to Chaptarr (author included) or monitored if it's already there, as an audiobook, an ebook or both, and Chaptarr starts searching for it right away
- **Read:** the book is unmonitored in Chaptarr
- Runs every few hours, with a small status page showing what changed and any books it couldn't match

![StorySync status page](docs/status-page.png)

## How it works

StoryGraph has no API, so StorySync signs in to your account with a headless browser and reads your To Read and Read shelf pages, a few times a day. It then uses Chaptarr's API to find each book with Chaptarr's own book search, matching on title **and** author while ignoring differences like subtitles, series names, "The" and punctuation. New books are added using your default Chaptarr root folder and profiles for each format, so there's nothing to configure there. StorySync never touches Chaptarr's database.

If StoryGraph can't be read fully on a run, StorySync changes nothing and tries again next time.

## Install

You need Docker, Chaptarr, and a StoryGraph account.

```sh
mkdir storysync && cd storysync
curl -L https://github.com/theprinceofspace/storysync/archive/refs/heads/main.tar.gz | tar xz --strip-components=1
cp .env.example .env
nano .env        # fill in your StoryGraph sign-in, username and Chaptarr API key
docker compose up -d --build
```

Then open `http://your-server:8790` to see the status page. The first sync starts right away.

**Your StoryGraph username** is the last part of your profile address: `app.thestorygraph.com/profile/` followed by the name.
**Your Chaptarr API key** is in Chaptarr under Settings, General.

If Chaptarr runs on a different machine, set `CHAPTARR_URL` to its address, like `http://192.168.1.20:8789`.

## Settings

On the status page you can choose:

- **Audiobooks / Ebooks:** which formats to add for To Read books. Tick both if you keep both, or just one
- **Search right away:** start Chaptarr's search as soon as a book is added or monitored
- **Unmonitor books you've read**

Settings saved on the page take priority over `.env`. Everything else, like how often it syncs, is in `.env`, explained in `.env.example`. To try it without changing anything, set `DRY_RUN=true` and watch the logs.

## Books it couldn't match

Some books won't be found in Chaptarr's search, often small-press titles or editions with very different names. They're listed on the status page and retried once a day. You can always add them in Chaptarr by hand.

## Good to know

- **Use it for your own shelves.** StorySync reads only the shelves of the account you sign in with, slowly, like a person checking their lists a few times a day. StoryGraph's terms don't cover automated access either way, so use it at your own discretion. If StoryGraph ever shows a bot check, StorySync stops for that run instead of trying to get around it.
- **Your StoryGraph password stays on your server**, in `.env`. StorySync saves a sign-in session in the `data` folder so it doesn't need to sign in every time.
- **The status page has no login**, so keep it on your home network.
- If StoryGraph changes its page layout, shelf reading may break until StorySync is updated. Please open an issue if that happens.

## How this was built

I wrote the first version of this as a personal script with help from Claude, an AI assistant, but it never worked reliably. This public version was rebuilt with Claude from the ground up, using Chaptarr's published API. Details are in [ai-declaration.md](ai-declaration.md).

If something breaks, please [open an issue](https://github.com/theprinceofspace/storysync/issues).

## License

MIT
