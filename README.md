# StorySync

Keep [Chaptarr](https://github.com/Chaptarr/chaptarr) in step with your reading lists on [StoryGraph](https://app.thestorygraph.com), [Goodreads](https://www.goodreads.com) or [Hardcover](https://hardcover.app).

- **To Read:** each book is added to Chaptarr (author included) or monitored if it's already there, as an audiobook, an ebook or both, and Chaptarr starts searching for it right away
- **Read:** the book is unmonitored in Chaptarr, unless someone else in the house still has it on their To Read shelf
- **Everyone in the house:** add an account for each reader, and mix services. One person can be on StoryGraph while another is on Goodreads
- Set up entirely on a web page, which also shows what changed and any books it couldn't match

![StorySync status page](docs/status-page.png)

Chaptarr can already import from Goodreads and Hardcover lists. What StorySync adds is the other direction (unmonitoring what's been read), StoryGraph support, and a whole household in one place.

## How it works

Each reader's lists are read a few times a day:

| Service | How | What you need |
|---|---|---|
| StoryGraph | Has no API, so StorySync signs in with a headless browser and reads the shelf pages | Username, email and password |
| Goodreads | Shelf RSS feeds | The RSS link from the bottom of the Want to Read shelf (it includes a private key, so the profile can stay private). Goodreads only shares the 100 books most recently added to each shelf |
| Hardcover | Hardcover's API | A personal API token from Hardcover's Settings, API |

StorySync then finds each book through Chaptarr's API. Goodreads and Hardcover books are looked up by their exact IDs, which Chaptarr understands. Otherwise it uses Chaptarr's book search, matching on title **and** author while ignoring differences like subtitles, series names, "The" and punctuation. New books are added using your default Chaptarr root folder and profiles for each format, so there's nothing to configure there. StorySync never touches Chaptarr's database.

If a reader's list can't be read on a run, their books are skipped and nothing is unmonitored until it works again.

## Install

You need Docker, Chaptarr, and a StoryGraph, Goodreads or Hardcover account.

```sh
mkdir storysync && cd storysync
curl -L https://github.com/theprinceofspace/storysync/archive/refs/heads/main.tar.gz | tar xz --strip-components=1
docker compose up -d --build
```

Then open `http://your-server:8790` and:

1. **Create a password** for the StorySync page. It holds sign-in details, so it's protected.
2. **Add a reader:** a name, their service, and what that service needs (see the table above). Add one for each person in the house.
3. **Connect Chaptarr:** its address (like `http://192.168.1.20:8789`) and API key, from Chaptarr's Settings, General. Use **Test connection** to check it.

The first sync starts as soon as everything is filled in.

**A StoryGraph username** is the last part of the profile address: `app.thestorygraph.com/profile/` followed by the name. You can paste the whole address.
**The Goodreads RSS link** is at the very bottom of the Want to Read shelf (My Books, Want to Read). Right-click it and copy the link.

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

- **Use it for your own household's lists.** StorySync reads lists slowly, like a person checking them a few times a day. StoryGraph has no API and its terms don't cover automated access either way, so use the StoryGraph option at your own discretion. If StoryGraph ever shows a bot check, StorySync stops for that run instead of trying to get around it.
- **Sign-in details stay on your server**, in the `data` folder, readable only by StorySync. Saved passwords and keys are never shown on the page again. StorySync also saves a StoryGraph sign-in session per reader so it doesn't sign in every time.
- **Keep the page on your home network.** It has its own password, but there's no reason to put it on the internet.
- If StoryGraph changes its page layout, shelf reading may break until StorySync is updated. Please open an issue if that happens.

## How this was built

I wrote the first version of this as a personal script with help from Claude, an AI assistant, but it never worked reliably. This public version was rebuilt with Claude from the ground up, using Chaptarr's published API. Details are in [ai-declaration.md](ai-declaration.md).

If something breaks, please [open an issue](https://github.com/theprinceofspace/storysync/issues).

## License

MIT
