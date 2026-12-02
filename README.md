# utm-check

Audit UTM-tagged URLs for analytics hygiene before they go live.

Broken UTM tags are a quiet source of bad data: `Facebook` and `facebook` become two
sources in GA4, a typo like `utm_campain` drops the campaign, a `#` in the wrong place hides
every parameter, and a hardcoded `gclid` corrupts attribution. `utm-check` finds these problems
in a list of URLs, reports them, and can write a corrected list for you.

Pure Python 3.10+, standard library only, no dependencies.

## Install

```bash
pip install git+https://github.com/deny32324/utm-check
```

## Usage

```bash
utm-check urls.txt                    # one URL per line
utm-check ads_export.csv              # CSV, URL column auto-detected (url / final url / link)
utm-check export.csv --column "Landing page"
utm-check urls.txt --json             # machine-readable report
utm-check urls.txt --fix fixed.txt    # write corrected URLs
utm-check urls.txt --require utm_source,utm_medium,utm_campaign,utm_content
utm-check urls.txt --allow-medium influencer,podcast
cat urls.txt | utm-check -            # read from stdin
```

Options:

| Option | Description |
| --- | --- |
| `--require LIST` | Comma-separated required parameters (default `utm_source,utm_medium,utm_campaign`) |
| `--allow-medium LIST` | Extra `utm_medium` values to accept besides the GA4 channel list |
| `--column NAME` | CSV column holding the URLs |
| `--csv` | Force CSV parsing (files ending in `.csv` are parsed as CSV automatically) |
| `--json` | Print the report as JSON |
| `--fix OUT` | Write corrected URLs, one per line, in input order |
| `--all` | Also list URLs that have no issues |
| `--strict` | Exit with code 1 on warnings too |

Exit codes: `0` no errors, `1` at least one error (or a warning with `--strict`), `2` bad input.
That makes it easy to use in CI or a pre-launch checklist.

## What it checks

Per URL:

| Code | Level | Problem |
| --- | --- | --- |
| `missing` | error | A required parameter is absent or empty |
| `unknown-utm` | error | Unknown `utm_*` key, with a suggestion (`utm_campain` -> `utm_campaign`) |
| `key-case` | error | Parameter name is not lowercase (`UTM_Source`) |
| `duplicate` | error | The same parameter appears more than once |
| `fragment-before-query` | error | `#` placed before `?`, so the UTM parameters never reach analytics |
| `click-id` | error | Hardcoded `gclid`, `fbclid`, `msclkid`, `ttclid`, `gbraid`, `wbraid`, ... |
| `space` / `unencoded` / `bad-percent` | error | Raw spaces, unsafe characters or broken `%` encoding |
| `uppercase` | warning | Uppercase letters in a UTM value (GA4 is case-sensitive) |
| `whitespace` | warning | Leading or trailing whitespace in a value |
| `medium` | warning | `utm_medium` does not match a GA4 default channel group, so traffic lands in "Unassigned" |
| `no-scheme` | warning | URL does not start with `http://` or `https://` |

Accepted mediums follow the GA4 default channel group rules: `cpc`, `ppc`, `cpm`, `paid*`,
`retargeting`, `email`, `organic`, `social`, `social-network`, `social-media`, `sm`,
`referral`, `app`, `link`, `affiliate`, `display`, `banner`, `interstitial`, `audio`, `sms`,
`push`, `mobile`, `notification`, `video`, `(none)` and more.

Across all URLs, a consistency report groups values of `utm_source`, `utm_medium` and
`utm_campaign` that are the same thing written differently: `Facebook` / `facebook` / `fb`,
`spring_sale` / `Spring-Sale` / `spring sale`.

### What `--fix` changes

Lowercases UTM keys and values, trims and collapses whitespace, encodes spaces and unsafe
characters, moves the query before the `#` fragment, renames obvious key typos, drops duplicate
parameters (the first one wins) and removes hardcoded click IDs. Non-UTM parameters are kept
as they are. It does not merge aliases like `fb` into `facebook`; the consistency report shows
those so you can decide.

## Example output

```text
$ utm-check urls.txt --fix fixed.txt
[WRN] line 2: https://shop.example.com/?utm_source=Facebook&utm_medium=paid_social&utm_campaign=Spring_Sale
      warning uppercase              utm_source='Facebook' contains uppercase letters (GA4 is case-sensitive)
      warning uppercase              utm_campaign='Spring_Sale' contains uppercase letters (GA4 is case-sensitive)
[ERR] line 3: https://shop.example.com/?utm_source=fb&utm_medium=social&utm_campain=spring_sale
      error   unknown-utm            unknown UTM parameter 'utm_campain' (did you mean 'utm_campaign'?)
      error   missing                required parameter 'utm_campaign' is missing or empty
[ERR] line 4: https://shop.example.com/landing#offer?utm_source=newsletter&utm_medium=email&utm_campaign=spring_sale
      error   fragment-before-query  '#' appears before '?': everything after '#' is never sent to the server, so analytics will not see the UTM parameters
[ERR] line 5: https://shop.example.com/?utm_source=facebook&utm_medium=facebook&utm_campaign=spring sale&fbclid=IwAR123
      error   space                  URL contains unencoded spaces
      error   click-id               'fbclid' is hardcoded; click IDs are added automatically per click and a fixed one corrupts attribution
      warning medium                 utm_medium='facebook' does not match a GA4 default channel group (traffic will land in 'Unassigned')
[ERR] line 6: https://shop.example.com/?utm_source=google&utm_medium=cpc&utm_campaign=brand&utm_medium=ppc
      error   duplicate              parameter 'utm_medium' appears 2 times

Consistency: same value written differently across URLs
  utm_source: 'Facebook' x1, 'facebook' x1, 'fb' x1
  utm_campaign: 'Spring_Sale' x1, 'spring sale' x1, 'spring_sale' x2

6 URLs checked: 1 clean, 6 errors, 3 warnings, 2 inconsistent value groups
Corrected URLs written to fixed.txt
```

## Use as a library

```python
from utm_check import check_url, fix_url

for issue in check_url("https://example.com/?utm_source=Google&utm_medium=cpc"):
    print(issue.level, issue.code, issue.message)

print(fix_url("https://example.com/#top?utm_source=Google&utm_medium=CPC&utm_campaign=Brand"))
# https://example.com/?utm_source=google&utm_medium=cpc&utm_campaign=brand#top
```

## Contributing

Issues and pull requests are welcome.

```bash
git clone https://github.com/deny32324/utm-check
cd utm-check
pip install -e . pytest
pytest -q
```

Please keep the tool dependency-free (standard library only), add a test for every new check,
and describe real-world examples of the problem in your pull request. If GA4 changes its default
channel group rules, updates to the medium list are especially welcome.

## License

MIT, see [LICENSE](LICENSE).
