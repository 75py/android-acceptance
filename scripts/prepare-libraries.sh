#!/usr/bin/env bash
# Maven Central often refuses the build machines of GitHub (429 Too Many Requests), and the build then fails. This lets
# every Gradle build on this machine
# - look for libraries in the copy of Maven Central on Google Cloud Storage first. Google runs it, but does not call it a
#   supported product: https://storage-download.googleapis.com/maven-central/index.html
#   What is not there still comes from the repositories of the app. This only works when settings.gradle names these.
# - try a refused download up to 7 times instead of 3, and wait 1, 2, 4, 8, 16 and 32 seconds between.
# Usage: prepare-libraries.sh
set -euo pipefail

home="${GRADLE_USER_HOME:-$HOME/.gradle}"
mkdir -p "$home/init.d"
if ! grep -qs max.tentatives "$home/gradle.properties"; then
  printf '\nsystemProp.org.gradle.internal.repository.max.tentatives=7\n' >> "$home/gradle.properties"
fi
cat > "$home/init.d/maven-central-copy.gradle" <<'EOF'
def copy = 'https://maven-central.storage-download.googleapis.com/maven2/'
beforeSettings { settings ->
  settings.pluginManagement.repositories { google(); maven { url = copy }; gradlePluginPortal() }
  settings.dependencyResolutionManagement.repositories { google(); maven { url = copy } }
}
allprojects { buildscript.repositories { google(); maven { url = copy } } }
EOF
