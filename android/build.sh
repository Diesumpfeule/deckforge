#!/usr/bin/env bash
# Builds build/deckforge.apk without Gradle. Override JDK, TOOLS or ANDROID_JAR if yours live elsewhere.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
JDK="${JDK:-$HOME/.cache/rpymod-android/jdk}"
TOOLS="${TOOLS:-$HOME/.local/share/rpymod/build-tools/android-14}"
ANDROID_JAR="${ANDROID_JAR:-$HOME/.cache/rpymod-android/plat/android-34-ext10/android.jar}"
export JAVA_HOME="$JDK" PATH="$JDK/bin:$PATH"

rm -rf build/classes build/dex build/*.apk
mkdir -p build/classes build/dex
javac --release 8 -Xlint:-options -classpath "$ANDROID_JAR" -d build/classes MainActivity.java
"$TOOLS/d8" --lib "$ANDROID_JAR" --min-api 28 --output build/dex build/classes/local/deckforge/*.class
"$TOOLS/aapt2" link -o build/unsigned.apk -I "$ANDROID_JAR" --manifest AndroidManifest.xml \
  --min-sdk-version 28 --target-sdk-version 33
(cd build/dex && python3 -c 'import zipfile; zipfile.ZipFile("../unsigned.apk","a").write("classes.dex")')
"$TOOLS/zipalign" -f 4 build/unsigned.apk build/aligned.apk
# your own signing key, kept outside git; updates need the same one
[ -e signing.keystore ] || keytool -genkeypair -keystore signing.keystore -storepass android -keypass android \
  -alias deckforge -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=deckforge"
"$TOOLS/apksigner" sign --ks signing.keystore --ks-pass pass:android --out build/deckforge.apk build/aligned.apk
echo "built $PWD/build/deckforge.apk"
