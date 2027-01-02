# Android acceptance tests

GitHub Actions that drive an Android app on an emulator the way a person does, and show every step with
a screenshot. They are the parts that the acceptance tests of these apps have in common:

- [Overlay Battery Bar](https://github.com/75py/Android-OverlayBatteryBar)
- [Temporary Brightness](https://github.com/75py/Android-TemporaryBrightness)
- [Aplin](https://github.com/75py/Aplin)
- [Debug Assistant](https://github.com/75py/DebugAssistant)
- [Foldlytics](https://github.com/75py/foldlytics-android)
- [Shortcut to System Update](https://github.com/75py/YourSystemIsUpToDate)

The tests themselves, and the list of what the app should do, stay in the repository of each app.
This is made for these apps, and the pages with the results are in Japanese.

## The actions

| Action | What it does |
| --- | --- |
| `75py/android-acceptance` | Builds the app, checks that it does not ask for forbidden permissions (`INTERNET` unless told otherwise), runs the tests on an emulator, compares the screenshots with those of `main`, and uploads the results. Fails unless every test ran and passed, and when the app crashed meanwhile. See [below](#when-something-crashes). |
| `75py/android-acceptance/publish` | Puts the results in the `acceptance-results` branch, where GitHub shows them as a page. After a success on `main`, also keeps the screenshots in `acceptance-baseline` for the next comparison. |
| `75py/android-acceptance/docs-only` | Tells whether a pull request only changes documents, so that the tests can be skipped. |
| `75py/android-acceptance/breaks` | Checks that the tests were tried on a broken app when a pull request changes them. See [below](#do-the-tests-notice-anything). |
| `75py/android-acceptance/emulator` | Only the emulator, for other tests that need one. |
| `75py/android-acceptance/libraries` | Maven Central often refuses the build machines (429). This lets Gradle look in the [copy on Google Cloud Storage](https://storage-download.googleapis.com/maven-central/index.html) first and try a refused download for longer. The first action does this too, so it is for the other workflows of an app. |

With `update-from`, the first action also tests an update: it builds the version of that tag too, and the tests can
install it, use it, and install the new one over it. See [below](#tests-of-an-update).

The inputs are described in the `action.yml` of each.

## How to use them

```yaml
name: Acceptance tests
on:
  pull_request:
  push:
    branches: [main]
permissions:
  contents: read
jobs:
  acceptance:
    runs-on: ubuntu-24.04
    timeout-minutes: 20
    steps:
      - uses: actions/checkout@<commit> # v7.0.1
        with:
          persist-credentials: false
      - uses: actions/setup-java@<commit> # v6.3.0
        with:
          distribution: temurin
          java-version: '17'
          cache: gradle
      - uses: 75py/android-acceptance@<commit> # main
        with:
          build: ./gradlew :app:assembleAcceptance :acceptance:assembleAcceptance --console=plain
          apk: app/build/outputs/apk/acceptance/app-acceptance.apk
          stop-after: 15  # See "When the tests hang".
          test: ./gradlew :acceptance:connectedAcceptanceAndroidTest --console=plain

  # A separate job, because only this one may write to the repository.
  publish:
    needs: acceptance
    if: ${{ !cancelled() && (github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository) }}
    runs-on: ubuntu-24.04
    permissions:
      contents: write
    concurrency:
      group: acceptance-results
    steps:
      - uses: 75py/android-acceptance/publish@<commit> # main
        with:
          result: ${{ needs.acceptance.result }}
```

What the tests must look like:

- They are in a module `acceptance/`, in Kotlin. Each is written as `@Test` and then `fun name()`.
- The screenshots are somewhere in `acceptance/build/outputs/`, named `<test>-<two digits>-<text>.png`. Each test
  leaves at least one.
- `acceptance/CHECKLIST.md` lists what the app should do in tables with five columns: number, action, expected
  result, `自動` (or anything else for what a person checks), and the tests with the numbers of their screenshots,
  such as `` `opensTheList` 01 02 ``. Every test must be in the list.
- `acceptance/ignored-areas.txt` (optional) names the parts of screenshots that change by themselves:
  `<screenshot> <left> <top> <right> <bottom>`.
- A test that does something again because the first time did not work writes a line for each time into
  `<test>-retries.txt` beside its screenshots. The page with the results then says so.
- A test that Gradle cannot run, such as one that restarts the device, is a script `scripts/<text>-test.py` with
  a line `NAME = "<test>"`. It writes a `TEST-<text>.xml` like Gradle's.

## When something crashes

With `apk`, Android 9 and newer show no dialogs about apps that crash or stop answering during the tests
(`hide_error_dialogs`), so that one about another app does not hide the app under test. In exchange, the run looks at
what Android recorded, and fails when the app under test crashed or stopped answering in any of its processes, even if
every test passed. The crashes of other apps are only listed on the page with the results.

- A crash that a test causes with `am crash` does not count.
- Instead of showing the dialog, Android ends an app that stops answering. So a test cannot wait until it answers again.
- Android 8 and older have no such setting, so the dialogs stay there. The crashes of the app count there too.
- Tests must not delete or change `hide_error_dialogs`. The dialogs would come back, but the app's crashes still count.
- Without `apk`, and in `75py/android-acceptance/emulator`, nothing of this happens: the dialogs stay as they are.

## When the tests hang

When a job reaches its `timeout-minutes`, GitHub stops everything, and nothing tells why. With `stop-after`, the action
stops the tests itself that many minutes after its own start. The run fails, and the folder `hang` of the results has a
picture of the screen, the log of the device, its activities, windows and processes, and what each Java program of the
build machine (Gradle, for example) was doing. The end of the log is also in the log of the job.

Choose 5 minutes less than `timeout-minutes`. Writing all this down takes up to 4 minutes when the device does not answer,
and the steps before the action need time too. Only the tests are stopped, not the build or the start of the emulator.

## Tests of an update

People get a new version over the one that they have, with their settings in it. The other tests start with a fresh
install and would not notice when an update loses them. Put the tests of the update in a module of their own, such as
`update/`, with its own `CHECKLIST.md`, and run them in a workflow of their own:

```yaml
      - uses: 75py/android-acceptance@<commit> # main
        with:
          module: update
          name: acceptance-results-update
          update-from: published
          update-build: ./gradlew :app:assembleAcceptance --console=plain
          update-apk: app/build/outputs/apk/acceptance/app-acceptance.apk
          build: ./gradlew :app:assembleAcceptance :update:assembleAcceptance --console=plain
          apk: app/build/outputs/apk/acceptance/app-acceptance.apk
          test: ./gradlew :update:connectedAcceptanceAndroidTest --console=plain
```

`published` is the newest [release](https://docs.github.com/en/repositories/releasing-projects-on-github) of the app's
repository that is not a prerelease and has a tag of only numbers and dots, such as `1.3.0`. So make a build for testers
a prerelease, and turn it into a full release once everybody gets it. Without such a release, the run fails. The tag of
one version also works, but somebody has to raise it after every release.

Each test removes the app, installs `/data/local/tmp/published.apk` with `pm install`, sets everything up, and then
installs `/data/local/tmp/new.apk` with `pm install -r`. Both are release builds signed with a **test key**, the debug
key of the machine. So this does not test the files that Google Play delivers, or its key.

## Do the tests notice anything?

A test that passes may have stopped looking. So each module has a `breaks.json`: ways to break the app that a person
would notice, and the tests that have to fail then.

```json
[
 {
  "id": "widget-dead",
  "what": "ウィジェットを押してもアプリが開かない",
  "expect": ["widgetOpensTheApp"],
  "edits": [["app/src/main/java/.../Widget.kt", "text that is there once", "what it is replaced with"]]
 }
]
```

With `break: <id>`, `75py/android-acceptance` breaks the app in its own copy of the sources, and passes only when these
tests failed. Each app has a workflow `break-check.yml` that does this for many breaks, one job each, started by hand for
a branch:

```yaml
on:
  workflow_dispatch:
    inputs:
      breaks:
        description: '"needed" for what the branch changes, "all", or ids with commas between them'
        default: needed
permissions:
  actions: read
  contents: read
jobs:
  list:
    runs-on: ubuntu-24.04
    outputs:
      acceptance: ${{ steps.breaks.outputs.acceptance }}
    steps:
      - uses: actions/checkout@<commit> # v7.0.1
      - id: breaks
        uses: 75py/android-acceptance/breaks@<commit> # main
        with:
          list: ${{ inputs.breaks }}
  acceptance:
    needs: list
    if: needs.list.outputs.acceptance != '[]'
    strategy:
      fail-fast: false
      max-parallel: 4
      matrix:
        id: ${{ fromJSON(needs.list.outputs.acceptance) }}
    name: acceptance/${{ matrix.id }}  # The check of the pull request looks for this name.
    # ... and then the steps of acceptance.yml, with "break: ${{ matrix.id }}"
```

`75py/android-acceptance/breaks` without `list` is the check. Put it before the tests in the job that a pull request
needs, with `actions: read`. It fails when

- a break does not fit the code any more, or expects a test that does not exist,
- no break is for a test, so nobody knows whether it notices anything, or
- a pull request changes tests or breaks, and the breaks that this needs were not noticed in a run of `break-check.yml`
  on its branch with the same tests. Needed are the new and changed breaks, and one break for each test that does
  something different now, also through a function or a constant that it uses. Comments do not count.

It cannot see whether a test failed for the right reason. Read the `BREAK-RESULT` lines in the logs of the jobs for that.

To check the permissions of an app by hand, with `ANDROID_HOME` set:

```sh
scripts/check-permissions.sh app-release.apk android.permission.INTERNET
```

## Changing something here

The apps pin a commit of `main`, so a change here reaches none of them until their own pull request updates it. Dependabot
opens that once a month, and the acceptance tests of the app run on it first. Do not add version tags: without them,
Dependabot takes the newest commit of `main`.

`python3 -m unittest discover tests` checks the scripts (needs Pillow). The workflow also runs everything with a
made-up app on real emulators.

## License

[Apache License 2.0](LICENSE)
