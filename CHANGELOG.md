# Changelog

## 1.0.0

First public release, rebuilt from an earlier personal script.

- Set up entirely on a password-protected web page: readers, Chaptarr connection and options
- Readers are added by pasting a profile link. StoryGraph sign-in details are only needed if StoryGraph requires them
- Several readers, each with their own account. A book is only unmonitored once nobody still has it on their To Read shelf
- Reads each reader's To Read and Read shelves
- To Read books are added to Chaptarr (author included) or monitored if already there, in the formats you choose, and searched for right away
- Read books are unmonitored
- Uses Chaptarr's own book search with forgiving title and author matching, and Chaptarr's default root folders and profiles
- The page shows the last sync, books it couldn't match, and a Run now button
- Books Chaptarr is still preparing are listed as waiting and checked again once a day, not reported as errors
- Dry run option to preview changes without touching Chaptarr
- Retries pages that load badly, never acts on a half-read shelf, and always closes its browser
