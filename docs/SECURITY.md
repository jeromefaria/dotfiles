# Security

Outstanding security obligations and a log of leaked-and-rotated credentials. The repo is **public** at github.com/jeromefaria/dotfiles — anything that ever reached `master` is assumed scraped.

## Outstanding actions

Anything in this section is a personal todo that survives shell history and conversation rot.

- None. Closed items move to the table below.

## Resolved actions

| Component | Action | When | Notes |
|---|---|---|---|
| Reddit OAuth (tuir) | App deleted at reddit.com/prefs/apps | resolved by uninstalling tuir | Client ID + secret were committed in `config/tuir/tuir.cfg:78-79`; tuir is no longer in use and the whole directory was removed in `cba64e4`. Imgur client_id in the same file was also redacted. |
| AWS Client VPN config (former employer) | Directory removed from HEAD | `cba64e4` | Files contained CA cert (expired 2024-03-18), internal hostname `vpn.intra.linkfire.co`, AWS endpoint ID, and contact email. Cert expiration limited the technical impact; professional-disclosure risk is the real consideration. |
| Picard.ini + vifminfo state | Untracked from HEAD | `3cd77af` | Recent-paths state embedded `~/Work/helpr/` paths and internal codebase names (smart-assistance, core-ionic2, HelprApp Core Data Flow). Untracking stops new leaks; the values remain in history. |
| Discogs personal API token | Token disabled at https://www.discogs.com/settings/developers | before 2026-11-30 (exact date not recorded) | Committed in plaintext in `config/beets/config.yaml:143` (added in `f9e96e8`, removed in `cba64e4`). The string is still readable in history across that range, but the credential is dead, so the exposure carries no live risk and history was deliberately left unrewritten. Separate credential from the OAuth `token`/`secret` pair in the gitignored `config/beets/discogs_token.json`, which is what the beets `discogs` plugin actually authenticates with — beets is unaffected. |
| Gmail app-specific password | Revoked at https://myaccount.google.com/apppasswords and replaced; macOS Keychain entry updated | 2026-06-22 | Exposure was via a verification step — running `mail/scripts/get-gmail-pass.sh` printed the password to stdout (intended for piping into mbsync) and the value entered the conversation buffer. Not a git-history leak. Replacement verified by `mail/scripts/sync-mail.sh` end-to-end. The script's print-to-stdout behaviour is intentional, but it does mean any future verification of the keychain entry should use `… \| wc -c` rather than re-running the script raw. |

## Commit references in this file

The SHAs above are checked against `master`, not against a local clone. A
history rewrite changes every SHA from its earliest touched commit onward, and
the pre-rewrite objects survive locally in the rewriter's own clone — so a
stale reference here still resolves on the machine that broke it and resolves
for nobody else.

This file's three references had all drifted that way: daf2ede, 8eece6a and
a0f4080 were pre-rewrite SHAs, two surviving only as dangling objects in this
clone and one gone entirely (named without backticks here so the check below
does not report its own prose as broken). `.git/filter-repo/commit-map`
recovered two of them; the third was found by subject. Re-check after any
rewrite with:

```bash
grep -oE '`[0-9a-f]{7,10}`' docs/SECURITY.md | tr -d '`' | sort -u \
  | while read -r sha; do
      git merge-base --is-ancestor "$sha" HEAD 2>/dev/null \
        || echo "not on master: $sha"
    done
```

## Why history rewrites aren't required

Once a credential or path is rotated/invalidated at its source, the git-history copies become inert — they can no longer authenticate anywhere or reach any reachable system. `git filter-repo` + force-push is therefore optional cleanup, not a security requirement.

The exception would be a credential that **can't** be rotated (a hard-coded API key on a service you don't control, a TLS private key that can't be re-issued, etc.). None of the items above fall in that bucket.

## Configuration hygiene patterns

These patterns are in place to prevent future leaks:

- `.gitignore` covers known secret-bearing files: `config/op/config`, `config/gh/hosts.yml`, `config/rclone/rclone.conf`, `config/beets/discogs_token.json`, `config/beets/secrets.yaml`, `config/AWSVPNClient/`, `ssh/config.local`.
- SSH and Git configs use a split portable / local pattern: `git/gitconfig.local.example` and `ssh/config.local.example` are tracked templates; the real `~/.gitconfig.local` and `~/.ssh/config.local` are untracked. See `git/README.md` and `ssh/README.md` for the conventions.
- macOS Keychain (`security` CLI + `UseKeychain yes` in SSH config) holds passphrases and tokens. Examples: GitHub SSH key passphrase, `mail/scripts/get-gmail-pass.sh` retrieves Gmail app password from Keychain.

## Reporting

If you find a credential or PII still committed to this repo, open a GitHub issue at https://github.com/jeromefaria/dotfiles/issues — no need to disclose the exact value in the issue body; just link to the line.
