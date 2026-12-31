# /update — Sync framework files from the upstream template

Bring the framework paths to the state of `janmarkuslanger/learn-with-ai`, branch `main`:
`AGENTS.md README.md LICENSE .gitignore protocol templates scripts .claude/commands`

**Never touch anything else** — above all `CURRICULUM.md`, `PROGRESS.md`, `concepts/`, `quizzes/`,
`katas/`, `deep-dives/`, `review/`. Never commit or push. Finish the run with the instructions you
are reading now, even if it replaces this file.

Run every command from the folder that contains `AGENTS.md`. First run `git rev-parse --show-prefix`:

- Succeeds with empty output → § With Git.
- Fails, or prints a path (the folder merely sits inside another repo) → § Without Git.

## With Git

### 1. Preview

```sh
set -- AGENTS.md README.md LICENSE .gitignore protocol templates scripts .claude/commands
up=refs/learn-with-ai/upstream
dirty=$(git status --short --untracked-files=all -- "$@"; git ls-files -v -- "$@" | grep '^[[:lower:]S]')
if [ -n "$dirty" ]; then
  printf 'ABORT: uncommitted changes\n%s\n' "$dirty"
elif ! git fetch --no-tags https://github.com/janmarkuslanger/learn-with-ai.git "+main:$up"; then
  echo "ABORT: fetch failed"
else
  {
    git rev-list "$up" | git -c core.quotePath=false diff-tree --stdin -r -m --root --no-commit-id --no-renames
    echo "="
    git -c core.quotePath=false diff-tree -r --no-renames HEAD "$up" -- "$@"
  } | awk '
    $0 == "=" { compare = 1; next }
    { file = substr($0, index($0, "\t") + 1) }
    !compare { known[$4, file] = 1; next }
    $5 == "A" { print (((getline line < file) >= 0) ? "blocked" : "add") "\t" file; next }
    $5 == "D" { print ((($3, file) in known) ? "delete" : "keep") "\t" file; next }
    { print ((($3, file) in known) ? "update" : "customised") "\t" file }'
  git --no-pager diff --no-ext-diff --stat HEAD "$up" -- "$@"
fi
```

- `ABORT` → report the reason and stop; nothing was changed. For uncommitted changes, ask the learner to commit them or move them away first (lines starting with `S` or a lowercase letter are tracked files hidden with `git update-index`: the learner must unhide them).
- No output after the fetch → everything is up to date: go to step 4.

The labels compare each committed file with every version upstream ever had at that path, so they also work in
repos that share no history with upstream:

| Label | Meaning | Action |
|---|---|---|
| `add` | new upstream | apply |
| `update` | unmodified older upstream version | apply |
| `customised` | content upstream never had | **ask** per file: overwrite, or keep |
| `blocked` | new upstream, but an ignored local file is in the way | skip and report: it is in no commit, so the learner must move it first |
| `delete` | unmodified, removed upstream | **ask** before deleting |
| `keep` | missing upstream, content upstream never had: the learner's own or customised file | keep and report; delete only if the learner names it |

### 2. Show and ask

Show the learner the labelled list with one line per file on what changes. Read the details with
`git --no-pager diff HEAD refs/learn-with-ai/upstream -- <file>` and show the full diff of every
`customised` file. Ask all questions in one message and wait for the answer. If nothing is
`customised` or `delete`, continue without asking. No answer means keep.

### 3. Apply

List files one by one, quoted, never folders: on a folder, `git restore` also deletes files that are missing upstream.

```sh
git restore --source=refs/learn-with-ai/upstream --worktree -- "<file>" "<file>"
```

For confirmed deletions only: `rm -- "<file>"`

### 4. Clean up

Run this whenever the fetch succeeded, even if nothing was applied:

```sh
git update-ref -d refs/learn-with-ai/upstream
```

Then go to § Finish.

## Without Git

### 1. Preview

```sh
set -- AGENTS.md README.md LICENSE .gitignore protocol templates scripts .claude/commands
tmp=$(mktemp -d) && mkdir "$tmp/new" "$tmp/old" &&
curl -fsSL -o "$tmp/main.tar.gz" https://github.com/janmarkuslanger/learn-with-ai/archive/refs/heads/main.tar.gz &&
tar -xzf "$tmp/main.tar.gz" -C "$tmp/new" --strip-components=1 &&
echo "TMP=$tmp" &&
{ find "$@" -type f 2>/dev/null; (cd "$tmp/new" && find "$@" -type f 2>/dev/null); } |
  grep -v __pycache__ | sort -u | while IFS= read -r file; do
    if [ ! -e "$file" ]; then printf 'add\t%s\n' "$file"
    elif [ ! -e "$tmp/new/$file" ]; then printf 'only local\t%s\n' "$file"
    elif ! cmp -s "$file" "$tmp/new/$file"; then printf 'differs\t%s\n' "$file"
    fi
  done
```

- No `TMP=` line → the download failed: report it and stop; nothing was changed.
- Only the `TMP=` line → everything is up to date: go to § Finish.

### 2. Show and ask

Show the list, and the differences with `diff -u "<file>" "<TMP>/new/<file>"`. Say plainly that without
Git history, local customisations cannot be told apart from outdated files. Ask once, before applying
anything: which `differs` files to overwrite, and which `only local` files to delete — these are either
removed upstream or the learner's own. No answer means keep.

### 3. Apply

Insert the printed `TMP` path and the `add` and confirmed `differs` files. Replaced and deleted files are backed up in `<TMP>/old`.

```sh
tmp="<TMP>"
for file in "<file>" "<file>"; do
  mkdir -p "$(dirname "$tmp/old/$file")" "$(dirname "$file")"
  if [ -e "$file" ]; then cp -p "$file" "$tmp/old/$file" || { echo "FAILED: $file"; break; }; fi
  cp "$tmp/new/$file" "$file" || { echo "FAILED: $file"; break; }
done
```

`FAILED` → the listed file and all after it were not updated: say so, and offer to restore the replaced ones from `<TMP>/old`.

Confirmed deletions, one at a time: `mkdir -p "$(dirname "<TMP>/old/<file>")" && mv "<file>" "<TMP>/old/<file>"`

## Finish

1. Run `python3 scripts/check_progress.py`. On errors, list them and propose fixes, but edit `PROGRESS.md` only with the learner's go-ahead. If `python3` is unavailable, say so.
2. Report which files were updated, added, deleted and skipped (kept), with the reason for each skip; without Git, also the backup path. A kept `customised` file may no longer match the new framework — say so.
3. State that `CURRICULUM.md`, `PROGRESS.md` and the session notes were not touched by the update and that nothing was committed. With Git, remind the learner to commit: the next `/update` aborts on uncommitted framework changes.
