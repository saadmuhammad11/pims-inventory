# ANA's knowledge files

Every `.md` file in this folder (except this one) is something ANA can read
when answering. To teach her something new, add a file - no code changes.

Format:

    # Title shown in ANA's index
    > One line saying what the file covers and when to use it.

    The content, in Markdown. For how-to guides use "## Steps" with a numbered
    list, and keep button and page names exactly as they appear in the app.

- The file name (without `.md`) is the topic id: lower-case words joined by
  hyphens, e.g. `register-item.md`.
- Keep each file to one subject and under about 6,000 characters; ANA reads a
  whole file at a time.
- The files ship inside the backend image: run `./run.sh` after changing them.
- Never put patient data, passwords or anything confidential here - every
  signed-in user can ask ANA about it.
