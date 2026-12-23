import com.android.apksig.ApkSigner;
import com.android.apksig.ApkVerifier;
import java.io.*;
import java.nio.*;
import java.nio.channels.FileChannel;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.security.*;
import java.security.cert.X509Certificate;
import java.util.*;

/**
 * Signs and checks APKs with Google's apksig library. Run through sign.sh.
 *   sign   <in.apk> <out.apk> <keystore> <keystore.properties>   (APK Signature Scheme v2 + v3)
 *   verify <apk> [expected certificate SHA-256]
 * The password is only ever read from the properties file, never from the command line.
 */
public class ApkTool {
  static final int PAGE = 16384;

  public static void main(String[] a) throws Exception {
    if (a.length == 5 && a[0].equals("sign")) sign(new File(a[1]), new File(a[2]), a[3], a[4]);
    else if ((a.length == 2 || a.length == 3) && a[0].equals("verify"))
      System.exit(verify(new File(a[1]), a.length == 3 ? a[2] : null) ? 0 : 1);
    else throw new IllegalArgumentException("usage: see the comment in ApkTool.java");
  }

  static void sign(File in, File out, String keystore, String props) throws Exception {
    Properties p = new Properties();
    try (Reader r = Files.newBufferedReader(Path.of(props))) { p.load(r); }
    char[] store = p.getProperty("storePassword").toCharArray();
    String alias = p.getProperty("keyAlias");
    KeyStore ks = KeyStore.getInstance(new File(keystore), store);
    PrivateKey key = (PrivateKey) ks.getKey(alias, p.getProperty("keyPassword").toCharArray());
    List<X509Certificate> chain = new ArrayList<>();
    for (java.security.cert.Certificate c : ks.getCertificateChain(alias)) chain.add((X509Certificate) c);
    ApkSigner.SignerConfig signer = new ApkSigner.SignerConfig.Builder("ALLNET", key, chain).build();
    new ApkSigner.Builder(List.of(signer)).setInputApk(in).setOutputApk(out)
        .setV1SigningEnabled(false).setV2SigningEnabled(true).setV3SigningEnabled(true)
        .setV4SigningEnabled(false).setDebuggableApkPermitted(false)
        .setOtherSignersSignaturesPreserved(false).build().sign();
  }

  static boolean verify(File apk, String expected) throws Exception {
    ApkVerifier.Result r = new ApkVerifier.Builder(apk).build().verify();
    boolean ok = r.isVerified() && r.isVerifiedUsingV2Scheme() && r.isVerifiedUsingV3Scheme();
    System.out.println("verified=" + r.isVerified() + " v2=" + r.isVerifiedUsingV2Scheme() + " v3=" + r.isVerifiedUsingV3Scheme());
    for (Object e : r.getAllErrors()) System.out.println("  error: " + e);
    if (r.getSignerCertificates().size() != 1) { System.out.println("expected exactly one signer"); ok = false; }
    for (X509Certificate c : r.getSignerCertificates()) {
      String hex = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(c.getEncoded()));
      System.out.println("signer " + c.getSubjectX500Principal() + "\ncertificate SHA-256 " + hex);
      if (c.getSubjectX500Principal().getName().contains("Android Debug")) { System.out.println("signed with the public debug key"); ok = false; }
      if (expected != null && !expected.equalsIgnoreCase(hex)) { System.out.println("this is NOT the expected certificate"); ok = false; }
    }
    return aligned(apk) && ok;
  }

  /** Stored entries must start on 4 bytes, uncompressed .so files on 16 KB; 64-bit libraries need 16 KB load segments. */
  static boolean aligned(File apk) throws Exception {
    int libs = 0, packed = 0, bad = 0;
    try (FileChannel f = FileChannel.open(apk.toPath())) {
      ByteBuffer tail = read(f, Math.max(0, f.size() - 65557), (int) Math.min(65557, f.size()));
      int e = tail.limit() - 22;
      while (e >= 0 && tail.getInt(e) != 0x06054b50) e--;
      if (e < 0) throw new IOException("not a zip");
      ByteBuffer cd = read(f, Integer.toUnsignedLong(tail.getInt(e + 16)), tail.getInt(e + 12));
      for (int i = 0, n = Short.toUnsignedInt(tail.getShort(e + 10)), at = 0; i < n; i++) {
        int method = cd.getShort(at + 10), nl = Short.toUnsignedInt(cd.getShort(at + 28));
        long header = Integer.toUnsignedLong(cd.getInt(at + 42));
        byte[] nb = new byte[nl];
        cd.get(at + 46, nb);
        String name = new String(nb, StandardCharsets.UTF_8);
        at += 46 + nl + Short.toUnsignedInt(cd.getShort(at + 30)) + Short.toUnsignedInt(cd.getShort(at + 32));
        boolean so = name.startsWith("lib/") && name.endsWith(".so");
        if (method != 0) { if (so) packed++; continue; }
        ByteBuffer lh = read(f, header, 30);
        long data = header + 30 + Short.toUnsignedInt(lh.getShort(26)) + Short.toUnsignedInt(lh.getShort(28));
        if (data % (so ? PAGE : 4) != 0) { bad++; System.out.println("  misaligned: " + name + " at " + data); }
        if (!so) continue;
        libs++;
        ByteBuffer h = read(f, data, 64);
        if (h.get(4) != 2) continue; // 32-bit devices never use 16 KB pages
        long ph = h.getLong(32);
        for (int k = 0; k < h.getShort(56); k++) {
          ByteBuffer s = read(f, data + ph + (long) k * h.getShort(54), 56);
          if (s.getInt(0) == 1 && s.getLong(48) % PAGE != 0) { bad++; System.out.println("  load segment under 16 KB: " + name); break; }
        }
      }
    }
    System.out.println("alignment: " + (bad == 0 ? "ok" : bad + " problems") + ", " + libs + " uncompressed native libraries, " + packed + " compressed");
    return bad == 0;
  }

  static ByteBuffer read(FileChannel f, long at, int n) throws IOException {
    ByteBuffer b = ByteBuffer.allocate(n).order(ByteOrder.LITTLE_ENDIAN);
    while (b.hasRemaining()) if (f.read(b, at + b.position()) < 0) throw new EOFException();
    return b.flip();
  }
}
