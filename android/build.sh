#!/usr/bin/env bash
# Builds build/deckforge.apk without Gradle (javac + d8 + aapt2 + apksigner).
#
# You normally don't need this: install.sh downloads the app built by GitHub Actions.
# Tools: an Android SDK ($ANDROID_HOME, with build-tools and a platform) and a JDK – override with
# JDK, TOOLS (build-tools dir) or ANDROID_JAR.
# Signing: $DECKFORGE_KEYSTORE (+ _PASSWORD, _KEY_ALIAS) if set, else android/signing.keystore, which is
# made on your PC the first time and kept out of git. Updates need the same key – deckforge's installer
# removes and reinstalls the app when the key differs (it keeps nothing on the device).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/Android/Sdk}}"
newest() { ls -d "$1"/* 2>/dev/null | sort -V | tail -1; }
TOOLS="${TOOLS:-$(newest "$SDK/build-tools")}"
ANDROID_JAR="${ANDROID_JAR:-$(newest "$SDK/platforms")/android.jar}"
# the paths deckforge 1 was built with
[ -x "$TOOLS/d8" ] || TOOLS="$HOME/.local/share/rpymod/build-tools/android-14"
[ -f "$ANDROID_JAR" ] || ANDROID_JAR="$HOME/.cache/rpymod-android/plat/android-34-ext10/android.jar"
if [ -n "${JDK:-}" ]; then export JAVA_HOME="$JDK" PATH="$JDK/bin:$PATH"
elif [ -d "$HOME/.cache/rpymod-android/jdk" ] && ! command -v javac >/dev/null; then
  export JAVA_HOME="$HOME/.cache/rpymod-android/jdk" PATH="$HOME/.cache/rpymod-android/jdk/bin:$PATH"
fi
for t in javac "$TOOLS/d8" "$TOOLS/aapt2" "$TOOLS/zipalign" "$TOOLS/apksigner"; do
  command -v "$t" >/dev/null || { echo "missing: $t (set ANDROID_HOME, TOOLS or JDK)" >&2; exit 1; }
done
[ -f "$ANDROID_JAR" ] || { echo "missing: android.jar (set ANDROID_JAR)" >&2; exit 1; }

rm -rf build/classes build/dex build/*.apk
mkdir -p build/classes build/dex
javac --release 8 -Xlint:-options -classpath "$ANDROID_JAR" -d build/classes MainActivity.java
"$TOOLS/d8" --lib "$ANDROID_JAR" --min-api 28 --output build/dex build/classes/local/deckforge/*.class
"$TOOLS/aapt2" link -o build/unsigned.apk -I "$ANDROID_JAR" --manifest AndroidManifest.xml \
  --min-sdk-version 28 --target-sdk-version 34
(cd build/dex && python3 -c 'import zipfile; zipfile.ZipFile("../unsigned.apk","a").write("classes.dex")')
"$TOOLS/zipalign" -f 4 build/unsigned.apk build/aligned.apk

if [ -n "${DECKFORGE_KEYSTORE:-}" ]; then
  "$TOOLS/apksigner" sign --ks "$DECKFORGE_KEYSTORE" --ks-pass env:DECKFORGE_KEYSTORE_PASSWORD \
    --ks-key-alias "${DECKFORGE_KEY_ALIAS:-deckforge}" --out build/deckforge.apk build/aligned.apk
else
  [ -e signing.keystore ] || keytool -genkeypair -keystore signing.keystore -storepass android -keypass android \
    -alias deckforge -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=deckforge"
  "$TOOLS/apksigner" sign --ks signing.keystore --ks-pass pass:android --out build/deckforge.apk build/aligned.apk
fi
echo "built $PWD/build/deckforge.apk"
