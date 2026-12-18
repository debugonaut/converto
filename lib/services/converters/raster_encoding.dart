import 'dart:io';
import 'dart:typed_data';

import 'package:archive/archive.dart' show getCrc32;
import 'package:image/image.dart' as img;

typedef JfifDensity = ({int unit, int x, int y});

class JpegMetadata {
  final Uint8List? profile;
  final JfifDensity? density;
  final int? components;

  const JpegMetadata(this.profile, this.density, this.components);

  factory JpegMetadata.read(Uint8List bytes) {
    final data = ByteData.sublistView(bytes);
    final parts = <int, Uint8List>{};
    var profileCount = 0;
    JfifDensity? density;
    int? components;
    for (var start = 2; start + 4 <= bytes.length;) {
      if (bytes[start++] != 0xff) break;
      while (start < bytes.length && bytes[start] == 0xff) {
        start++;
      }
      if (start + 3 > bytes.length) break;
      final marker = bytes[start++];
      if (marker == 0xda || marker == 0xd9) break;
      final length = data.getUint16(start);
      final end = start + length;
      if (length < 2 || end > bytes.length) break;
      final payload = start + 2;
      if (marker == 0xe0 && length >= 16 && _matches(bytes, payload, _jfif)) {
        density = (
          unit: bytes[payload + 7],
          x: data.getUint16(payload + 8),
          y: data.getUint16(payload + 10),
        );
      } else if (marker == 0xe2 &&
          length >= 16 &&
          _matches(bytes, payload, _iccHeader)) {
        final index = bytes[payload + 12];
        final count = bytes[payload + 13];
        if (index > 0 &&
            index <= count &&
            (profileCount == 0 || profileCount == count)) {
          profileCount = count;
          parts[index] = Uint8List.sublistView(bytes, payload + 14, end);
        }
      } else if (marker >= 0xc0 &&
          marker <= 0xcf &&
          marker != 0xc4 &&
          marker != 0xc8 &&
          marker != 0xcc &&
          length >= 8) {
        components = bytes[payload + 5];
      }
      start = end;
    }
    Uint8List? profile;
    if (profileCount > 0 && parts.length == profileCount) {
      final builder = BytesBuilder(copy: false);
      for (var index = 1; index <= profileCount; index++) {
        builder.add(parts[index]!);
      }
      profile = builder.takeBytes();
    }
    return JpegMetadata(profile, density, components);
  }
}

const _jfif = [0x4a, 0x46, 0x49, 0x46, 0];
const _iccHeader = [
  0x49,
  0x43,
  0x43,
  0x5f,
  0x50,
  0x52,
  0x4f,
  0x46,
  0x49,
  0x4c,
  0x45,
  0,
];

bool _matches(Uint8List bytes, int offset, List<int> expected) {
  if (bytes.length < offset + expected.length) return false;
  for (var index = 0; index < expected.length; index++) {
    if (bytes[offset + index] != expected[index]) return false;
  }
  return true;
}

Uint8List encodeJpeg(
  img.Image image, {
  required int quality,
  JfifDensity? density,
}) {
  // JPEG has no alpha channel. Composite against white in the image's RGB space.
  if (image.hasAlpha) {
    final opaque = img.Image(
      width: image.width,
      height: image.height,
      exif: image.exif,
      iccp: image.iccProfile,
    );
    img.fill(opaque, color: img.ColorRgb8(255, 255, 255));
    image = img.compositeImage(opaque, image);
  }
  final bytes = img.encodeJpg(image, quality: quality);
  if (density != null) {
    ByteData.sublistView(bytes)
      ..setUint8(13, density.unit)
      ..setUint16(14, density.x)
      ..setUint16(16, density.y);
  }
  final profile = image.iccProfile?.decompressed();
  if (profile == null || profile.isEmpty) return bytes;
  // JPEG APP2 stores the profile in ordered segments with a 16-bit length.
  const maxPayload = 65519;
  final count = (profile.length + maxPayload - 1) ~/ maxPayload;
  if (count > 255)
    throw const FormatException('The ICC profile is too large for JPEG.');
  final result = BytesBuilder(copy: false)
    ..add(Uint8List.sublistView(bytes, 0, 20));
  for (var index = 0; index < count; index++) {
    final start = index * maxPayload;
    final end = (start + maxPayload).clamp(0, profile.length);
    final size = end - start + 16;
    result
      ..add([0xff, 0xe2, size >> 8, size & 0xff])
      ..add(_iccHeader)
      ..add([index + 1, count])
      ..add(Uint8List.sublistView(profile, start, end));
  }
  result.add(Uint8List.sublistView(bytes, 20));
  return result.takeBytes();
}

/// Updates the physical resolution without decoding or changing the pixels.
Uint8List setPngDpi(Uint8List bytes, int dpi) {
  const phys = 0x70485973;
  const afterHeader = 33;
  final pixelsPerMeter = (dpi / 0.0254).round();
  final chunk = Uint8List(21);
  final header = ByteData.sublistView(chunk)
    ..setUint32(0, 9)
    ..setUint32(4, phys)
    ..setUint32(8, pixelsPerMeter)
    ..setUint32(12, pixelsPerMeter)
    ..setUint8(16, 1);
  header.setUint32(17, getCrc32(Uint8List.sublistView(chunk, 4, 17)));
  final data = ByteData.sublistView(bytes);
  final result = BytesBuilder(copy: false)
    ..add(Uint8List.sublistView(bytes, 0, afterHeader))
    ..add(chunk);
  for (var start = afterHeader; start + 12 <= bytes.length;) {
    final end = start + 12 + data.getUint32(start);
    final type = data.getUint32(start + 4);
    if (type == 0x49444154) {
      result.add(Uint8List.sublistView(bytes, start));
      return result.takeBytes();
    }
    if (type != phys) result.add(Uint8List.sublistView(bytes, start, end));
    start = end;
  }
  throw const FormatException('Incomplete rendered PNG.');
}

/// Compress the existing filtered PNG rows, keeping the ancillary and animation
/// chunks verbatim. The caller has already validated the decoded image.
Uint8List compressPng(Uint8List bytes) {
  const idat = 0x49444154;
  final data = ByteData.sublistView(bytes);
  final compressedRows = BytesBuilder(copy: false);
  int? first;
  var last = 0;
  var sawEnd = false;
  for (var start = 8; start + 12 <= bytes.length;) {
    final length = data.getUint32(start);
    final end = start + 12 + length;
    if (end > bytes.length)
      throw const FormatException('Incomplete PNG chunk.');
    final type = data.getUint32(start + 4);
    if (type == idat) {
      if (first != null && last != start) {
        throw const FormatException('PNG image data must be consecutive.');
      }
      first ??= start;
      last = end;
      compressedRows.add(Uint8List.sublistView(bytes, start + 8, end - 4));
    } else if (type == 0x49454e44) {
      sawEnd = true;
      break;
    }
    start = end;
  }
  if (first == null || !sawEnd)
    throw const FormatException('Incomplete PNG image.');
  final packed = ZLibCodec(
    level: 9,
  ).encode(zlib.decode(compressedRows.takeBytes()));
  if (packed.length + 12 >= last - first) return bytes;
  final chunk = Uint8List(packed.length + 12);
  final header = ByteData.sublistView(chunk)
    ..setUint32(0, packed.length)
    ..setUint32(4, idat);
  chunk.setRange(8, chunk.length - 4, packed);
  header.setUint32(
    chunk.length - 4,
    getCrc32(Uint8List.sublistView(chunk, 4, chunk.length - 4)),
  );
  return (BytesBuilder(copy: false)
        ..add(Uint8List.sublistView(bytes, 0, first))
        ..add(chunk)
        ..add(Uint8List.sublistView(bytes, last)))
      .takeBytes();
}

Uint8List encodeCompatibleBmp(img.Image image) {
  if (image.hasAlpha && image.any((pixel) => pixel.a < pixel.maxChannelValue)) {
    // The existing 32-bit encoder supplies the channel masks and alpha.
    return img.encodeBmp(
      image.convert(format: img.Format.uint8, numChannels: 4),
    );
  }
  final stride = (image.width * 3 + 3) & ~3;
  final length = stride * image.height;
  final bytes = Uint8List(54 + length);
  final header = ByteData.sublistView(bytes)
    ..setUint16(0, 0x4d42, Endian.little)
    ..setUint32(2, bytes.length, Endian.little)
    ..setUint32(10, 54, Endian.little)
    ..setUint32(14, 40, Endian.little)
    ..setInt32(18, image.width, Endian.little)
    ..setInt32(22, image.height, Endian.little)
    ..setUint16(26, 1, Endian.little)
    ..setUint16(28, 24, Endian.little)
    ..setUint32(34, length, Endian.little);
  final density = image.exif.imageIfd;
  final unit = density.resolutionUnit;
  final multiplier = unit == 2 ? 100 / 2.54 : (unit == 3 ? 100.0 : 0.0);
  header
    ..setInt32(
      38,
      ((density.xResolution?.toDouble() ?? 0) * multiplier).round(),
      Endian.little,
    )
    ..setInt32(
      42,
      ((density.yResolution?.toDouble() ?? 0) * multiplier).round(),
      Endian.little,
    );
  for (final pixel in image) {
    final offset = 54 + stride * (image.height - 1 - pixel.y) + pixel.x * 3;
    final gray = image.numChannels <= 2 && !image.hasPalette;
    bytes[offset] = ((gray ? pixel.rNormalized : pixel.bNormalized) * 255)
        .round();
    bytes[offset + 1] = ((gray ? pixel.rNormalized : pixel.gNormalized) * 255)
        .round();
    bytes[offset + 2] = (pixel.rNormalized * 255).round();
  }
  return bytes;
}

img.Image fitIconCanvas(img.Image image) {
  final larger = image.width > image.height ? image.width : image.height;
  final edge = larger.clamp(16, 256);
  if (larger > edge) {
    image = img.copyResize(
      image,
      width: (image.width * edge / larger).round().clamp(1, edge),
      height: (image.height * edge / larger).round().clamp(1, edge),
      interpolation: img.Interpolation.average,
    );
  }
  if (image.width == edge && image.height == edge) return image;

  // Square icons are portable across desktop readers. Center rectangular art
  // on transparent pixels at its original aspect ratio.
  final canvas = img.Image(
    width: edge,
    height: edge,
    numChannels: 4,
    iccp: image.iccProfile,
  );
  return img.compositeImage(
    canvas,
    image,
    dstX: (edge - image.width) ~/ 2,
    dstY: (edge - image.height) ~/ 2,
  );
}

Uint8List encodeLosslessTiff(img.Image image) {
  final document = img.ExifData();
  for (final (index, frame) in image.frames.indexed) {
    final ifd = document['ifd$index'];
    final format = frame.format == img.Format.uint16
        ? img.Format.uint16
        : img.Format.uint8;
    final pixels = frame.format == format && !frame.hasPalette
        ? frame
        : frame.convert(format: format, noAnimation: true);
    final channels = pixels.numChannels;
    final bits = pixels.bitsPerChannel;
    final raw = Uint8List(
      pixels.width * pixels.height * channels * (bits ~/ 8),
    );
    final rawData = ByteData.sublistView(raw);
    var offset = 0;
    for (final pixel in pixels) {
      for (var channel = 0; channel < channels; channel++) {
        final sample = pixel[channel].toInt();
        if (bits == 16) {
          rawData.setUint16(offset, sample);
          offset += 2;
        } else {
          raw[offset++] = sample;
        }
      }
    }
    final packed = ZLibCodec(level: 6).encode(raw);
    ifd[256] = img.IfdValueLong(pixels.width);
    ifd[257] = img.IfdValueLong(pixels.height);
    ifd[258] = img.IfdValueShort.list(List.filled(channels, bits));
    ifd[259] = img.IfdValueShort(8); // Deflate
    ifd[262] = img.IfdValueShort(channels <= 2 ? 1 : 2);
    ifd[273] = img.IfdValueUndefined.list(packed);
    ifd[277] = img.IfdValueShort(channels);
    ifd[278] = img.IfdValueLong(pixels.height);
    ifd[279] = img.IfdValueLong(packed.length);
    final metadata = frame.exif.imageIfd;
    for (final tag in [270, 271, 272, 282, 283, 296, 306, 315, 33432]) {
      if (metadata[tag] case final value?) ifd[tag] = value;
    }
    if (channels == 2 || channels == 4) {
      ifd[338] = img.IfdValueShort(2); // Unassociated alpha.
    }
    final profile = (frame.iccProfile ?? image.iccProfile)?.decompressed();
    if (profile != null) ifd[34675] = img.IfdValueUndefined.list(profile);
    final sorted = ifd.data.entries.toList()
      ..sort((a, b) => a.key.compareTo(b.key));
    ifd.data
      ..clear()
      ..addEntries(sorted);
  }
  final out = img.OutputBuffer();
  document.write(out);
  return out.getBytes();
}
