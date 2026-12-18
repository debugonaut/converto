import 'dart:io';
import 'package:image/image.dart' as img;
import 'package:pdf/pdf.dart';
import 'package:pdf/widgets.dart' as pw;
import '../../core/utils/file_utils.dart';
import '../../models/edit_options.dart';
import '../storage_service.dart';
import '../local_process.dart';
import 'base_converter.dart';
import 'raster_encoding.dart';

class ImageConverter extends BaseConverter {
  static String? get webpEncoder =>
      Platform.environment['CONVERTO_DISABLE_HELPERS'] == '1'
      ? null
      : LocalProcess.find('cwebp');

  @override
  String get name => 'Image Processing Engine';

  @override
  List<String> get supportedSourceFormats => [
    'jpg',
    'jpeg',
    'png',
    'webp',
    'bmp',
    'gif',
    'tiff',
    'tif',
    'ico',
  ];

  @override
  List<String> get supportedTargetFormats => [
    'pdf',
    'png',
    'jpg',
    'jpeg',
    'webp',
    'bmp',
    'tiff',
    'tif',
    'gif',
    'ico',
  ];

  @override
  Future<File> convert({
    required File sourceFile,
    required String targetFormat,
    ImageEditOptions? imageOptions,
    PdfEditOptions? pdfOptions,
    String? outputPath,
    void Function(double progress)? onProgress,
    bool editing = false,
    void Function(String)? onOriginalRetained,
  }) async {
    onProgress?.call(0.1);
    final cleanTarget = targetFormat.replaceAll('.', '').toLowerCase();
    if (!supportedTargetFormats.contains(cleanTarget)) {
      throw ArgumentError('Unsupported image output .$cleanTarget.');
    }
    final options = imageOptions ?? const ImageEditOptions();
    final quality = options.compressionQuality;
    if (quality < 1 || quality > 100) {
      throw ArgumentError('Quality must be 1-100.');
    }
    if (editing &&
        outputPath != null &&
        await FileSystemEntity.type(outputPath) == FileSystemEntityType.file &&
        await FileSystemEntity.identical(sourceFile.path, outputPath)) {
      throw ArgumentError(
        'Choose a different output path to protect the source image.',
      );
    }

    final bytes = await sourceFile.readAsBytes();
    final originalName = FileUtils.getBaseNameWithoutExtension(sourceFile.path);
    final storage = StorageService();
    final decoder = img.findDecoderForData(bytes);
    final jpeg = decoder is img.JpegDecoder;
    final jpegTarget = cleanTarget == 'jpg' || cleanTarget == 'jpeg';
    final tiffTarget = cleanTarget == 'tiff' || cleanTarget == 'tif';
    final sameFormat =
        decoder?.format.name == cleanTarget ||
        (jpeg && jpegTarget) ||
        (decoder is img.TiffDecoder && tiffTarget);
    final retainIfLarger = editing && sameFormat && !options.hasGeometry;

    Future<File> save(List<int> candidate, {String? retainReason}) async {
      final retain =
          retainReason != null ||
          (retainIfLarger && candidate.length >= bytes.length);
      final result = await storage.saveConvertedFile(
        originalName: originalName,
        targetExtension: cleanTarget,
        bytes: retain ? bytes : candidate,
        explicitDestinationPath: outputPath,
      );
      if (retain) {
        onOriginalRetained?.call(
          retainReason ??
              'Original saved because it was already as small or smaller.',
        );
      }
      onProgress?.call(1);
      return result;
    }

    if (cleanTarget == 'pdf' && jpeg && !options.hasGeometry) {
      // Embed original JPEG bytes to avoid generation loss.
      final pdf = pw.Document();
      final provider = pw.MemoryImage(bytes);
      pdf.addPage(
        pw.Page(
          pageFormat: PdfPageFormat.a4,
          margin: const pw.EdgeInsets.all(20),
          build: (_) =>
              pw.Center(child: pw.Image(provider, fit: pw.BoxFit.contain)),
        ),
      );
      return save(await pdf.save());
    }

    onProgress?.call(0.3);
    final jpegMetadata = jpeg ? JpegMetadata.read(bytes) : null;
    final pngInfo = decoder is img.PngDecoder
        ? decoder.startDecode(bytes) as img.PngInfo?
        : null;
    final webpInfo = decoder is img.WebPDecoder
        ? decoder.startDecode(bytes)
        : null;
    if (editing && webpInfo?.hasAnimation == true) {
      if (retainIfLarger && decoder!.numFrames() > 0) {
        return save(
          bytes,
          retainReason: 'Original saved to preserve the WebP animation.',
        );
      }
      throw UnsupportedError(
        'Animated WebP can be saved in its original format. Frame editing and conversion are currently unavailable.',
      );
    }

    img.Image? decoded;
    if (decoder is img.TiffDecoder && decoder.startDecode(bytes) != null) {
      decoded = decoder.decodeFrame(0);
      if (decoded != null && decoder.numFrames() > 1) {
        decoded.frameType = img.FrameType.page;
        for (var index = 1; index < decoder.numFrames(); index++) {
          final page = decoder.decodeFrame(index);
          if (page == null)
            throw FormatException('Could not decode TIFF page ${index + 1}.');
          decoded.addFrame(page);
        }
      }
    } else if (decoder is img.WebPDecoder &&
        webpInfo != null &&
        !webpInfo.hasAnimation) {
      decoded = await _decodeStillWebp(sourceFile, bytes, decoder);
    } else {
      decoded = decoder?.decode(bytes);
    }
    if (decoded == null) {
      throw FormatException('Failed to decode image from ${sourceFile.path}');
    }
    if (editing && jpegMetadata?.components == 4) {
      if (retainIfLarger) {
        return save(
          bytes,
          retainReason: 'Original saved to preserve CMYK color.',
        );
      }
      if (cleanTarget != 'pdf') {
        throw UnsupportedError(
          'Save CMYK JPEG in its original format to preserve its color space.',
        );
      }
    }

    // These formats retain pages, icon sizes, timing, and metadata most reliably
    // by keeping the original container for a compression-only request.
    if (retainIfLarger &&
        (decoder is img.TiffDecoder ||
            decoder is img.IcoDecoder ||
            decoder is img.GifDecoder ||
            decoder is img.BmpDecoder)) {
      return save(
        bytes,
        retainReason: 'Original saved to preserve its image data and metadata.',
      );
    }
    if (retainIfLarger && decoder is img.PngDecoder)
      return save(compressPng(bytes));

    if (decoder is img.IcoDecoder && decoded.frames.length > 1) {
      if (editing && cleanTarget == 'ico') {
        throw UnsupportedError(
          'Choose another output format to edit the largest size of a multi-size icon.',
        );
      }
      // For format conversion, ICO entries are alternate sizes of one icon.
      final best = decoded.frames.reduce(
        (a, b) => a.width * a.height >= b.width * b.height ? a : b,
      );
      decoded = img.Image.from(best, noAnimation: true);
    }
    if (editing && decoded.frames.length > 1) {
      final pages = decoder is img.TiffDecoder;
      final keepsFrames = pages
          ? tiffTarget
          : cleanTarget == 'png' || cleanTarget == 'gif';
      if (!keepsFrames && cleanTarget != 'pdf') {
        throw UnsupportedError(
          pages
              ? 'Choose TIFF or PDF to keep all pages.'
              : 'Choose PNG or GIF to keep all animation frames.',
        );
      }
    }
    if (pngInfo != null) decoded.loopCount = pngInfo.repeat;
    final profile =
        jpegMetadata?.profile ??
        webpInfo?.iccp ??
        (decoder is img.TiffDecoder
            ? decoded.exif.imageIfd[34675]?.toData()
            : null);
    if (profile != null) {
      decoded.iccProfile = img.IccProfile(
        'ICC',
        img.IccProfileCompression.none,
        profile,
      );
    }
    final targetProfile = editing && jpegTarget
        ? decoded.iccProfile?.decompressed()
        : null;
    if (targetProfile case final profile?) {
      // This encoder always emits three components and needs an RGB profile.
      if (profile.length >= 20 &&
          String.fromCharCodes(profile, 16, 20) != 'RGB ') {
        if (retainIfLarger) {
          return save(
            bytes,
            retainReason: 'Original saved to preserve its color profile.',
          );
        }
        throw UnsupportedError(
          'Choose PNG or TIFF to keep this color profile.',
        );
      }
    }
    if (editing &&
        decoded.iccProfile != null &&
        (cleanTarget == 'bmp' || cleanTarget == 'gif')) {
      throw UnsupportedError(
        'Choose PNG or TIFF to keep the embedded color profile.',
      );
    }
    if (editing &&
        decoded.bitsPerChannel > 8 &&
        !tiffTarget &&
        cleanTarget != 'png' &&
        cleanTarget != 'pdf') {
      throw UnsupportedError(
        'Choose PNG or TIFF to keep the original bit depth.',
      );
    }

    final orientation = decoded.exif.imageIfd.orientation ?? 1;
    if (orientation != 1) decoded = img.bakeOrientation(decoded);
    final loop = decoded.loopCount;
    onProgress?.call(0.5);
    if (options.hasGeometry) {
      decoded = _applyTransformations(decoded, options)..loopCount = loop;
    }
    if (cleanTarget == 'ico') {
      decoded = fitIconCanvas(decoded);
    }

    onProgress?.call(0.7);
    if (cleanTarget == 'pdf') {
      final pdfFile = await convertImagesToPdf(
        images: decoded.frames,
        originalName: originalName,
        outputPath: outputPath,
      );
      onProgress?.call(1);
      return pdfFile;
    }
    if (cleanTarget == 'webp') {
      final codec = webpEncoder;
      if (codec == null) {
        if (retainIfLarger) {
          return save(
            bytes,
            retainReason:
                'Original saved. WebP compression needs a local cwebp encoder.',
          );
        }
        throw UnsupportedError(
          'WebP encoding requires local cwebp. WebP input decoding is built in. No encoder is downloaded.',
        );
      }
      final temp = await Directory.systemTemp.createTemp('converto-webp-');
      try {
        final input = File(
          '${temp.path}/input.${retainIfLarger ? 'webp' : 'png'}',
        );
        await input.writeAsBytes(
          retainIfLarger ? bytes : img.encodePng(decoded),
        );
        final generated = File('${temp.path}/result.webp');
        await LocalProcess.run(codec, [
          '-quiet',
          '-metadata',
          'all',
          '-exact',
          if (editing && webpInfo?.format == img.WebPFormat.lossless) ...[
            '-z',
            '9',
          ] else ...[
            '-q',
            '$quality',
          ],
          input.path,
          '-o',
          generated.path,
        ]);
        return await save(await generated.readAsBytes());
      } finally {
        await temp.delete(recursive: true);
      }
    }

    final resolution = decoded.exif.imageIfd;
    final unit = resolution.resolutionUnit;
    var density = jpegMetadata?.density;
    if (density == null &&
        (unit == 2 || unit == 3) &&
        resolution.xResolution != null &&
        resolution.yResolution != null) {
      density = (
        unit: unit! - 1,
        x: resolution.xResolution!.toDouble().round().clamp(1, 65535),
        y: resolution.yResolution!.toDouble().round().clamp(1, 65535),
      );
    }
    if (pngInfo?.pixelDimensions case final pixels?) {
      if (pixels.unitSpecifier == 1) {
        density = (
          unit: 1,
          x: (pixels.xPxPerUnit * .0254).round().clamp(1, 65535),
          y: (pixels.yPxPerUnit * .0254).round().clamp(1, 65535),
        );
      }
    }
    if (density != null &&
        ((orientation >= 5) != (options.rotationDegrees % 180 != 0))) {
      density = (unit: density.unit, x: density.y, y: density.x);
    }
    if (density != null && density.unit != 0) {
      decoded.exif.imageIfd
        ..resolutionUnit = density.unit + 1
        ..xResolution = [density.x, 1]
        ..yResolution = [density.y, 1];
    }

    final encoded = switch (cleanTarget) {
      'png' =>
        img.PngEncoder(
          level: 6,
          pixelDimensions:
              pngInfo?.pixelDimensions ??
              (density?.unit == 1
                  ? img.PngPhysicalPixelDimensions.dpi(density!.x, density.y)
                  : null),
        ).encode(
          decoded.hasAnimation && decoded.hasPalette
              ? decoded.convert(format: img.Format.uint8, numChannels: 4)
              : decoded,
        ),
      'jpg' ||
      'jpeg' => encodeJpeg(decoded, quality: quality, density: density),
      'gif' => img.encodeGif(decoded),
      'ico' => img.encodeIco(decoded),
      'bmp' => encodeCompatibleBmp(decoded),
      'tif' || 'tiff' => encodeLosslessTiff(decoded),
      _ => throw ArgumentError('Unsupported image output .$cleanTarget.'),
    };
    onProgress?.call(0.9);
    return save(encoded);
  }

  Future<img.Image?> _decodeStillWebp(
    File source,
    List<int> bytes,
    img.WebPDecoder decoder,
  ) async {
    try {
      final decoded = decoder.decode(bytes);
      if (decoded != null) return decoded;
    } on RangeError {
      // image 4.3 can overflow its row buffer for valid indexed lossless WebP.
    } on img.ImageException {
      // Let the reference decoder distinguish unsupported and invalid inputs.
    }
    final codec = Platform.environment['CONVERTO_DISABLE_HELPERS'] == '1'
        ? null
        : LocalProcess.find('dwebp');
    if (codec == null) {
      throw UnsupportedError('This WebP needs the local dwebp decoder.');
    }
    final temp = await Directory.systemTemp.createTemp('converto-webp-decode-');
    try {
      final output = File('${temp.path}/decoded.png');
      await LocalProcess.run(codec, [
        '-quiet',
        '-o',
        output.path,
        source.absolute.path,
      ]);
      return img.decodePng(await output.readAsBytes());
    } finally {
      await temp.delete(recursive: true);
    }
  }

  img.Image _applyTransformations(img.Image src, ImageEditOptions options) {
    if ((options.targetWidth != null && options.targetWidth! < 1) ||
        (options.targetHeight != null && options.targetHeight! < 1)) {
      throw ArgumentError('Image dimensions must be positive.');
    }
    var result = src;

    // 1. Rotation
    if (options.rotationDegrees != 0) {
      result = img.copyRotate(result, angle: options.rotationDegrees);
    }

    // 2. Flips
    if (options.flipHorizontal) {
      result = img.copyFlip(result, direction: img.FlipDirection.horizontal);
    }
    if (options.flipVertical) {
      result = img.copyFlip(result, direction: img.FlipDirection.vertical);
    }

    // 3. Crop
    if (options.hasCrop) {
      if (options.cropX! < 0 ||
          options.cropY! < 0 ||
          options.cropWidth! < 1 ||
          options.cropHeight! < 1 ||
          options.cropX! + options.cropWidth! > result.width ||
          options.cropY! + options.cropHeight! > result.height) {
        throw ArgumentError('Crop rectangle must fit inside the image.');
      }
      result = img.copyCrop(
        result,
        x: options.cropX!,
        y: options.cropY!,
        width: options.cropWidth!,
        height: options.cropHeight!,
      );
    }

    // 4. Resize
    if (options.targetWidth != null || options.targetHeight != null) {
      result = img.copyResize(
        result,
        width: options.targetWidth,
        height: options.targetHeight,
        interpolation: img.Interpolation.linear,
      );
    }

    return result;
  }

  /// Converts single or multiple images into a merged PDF document
  Future<File> convertImagesToPdf({
    required List<img.Image> images,
    required String originalName,
    String? outputPath,
    PdfPageFormat pageFormat = PdfPageFormat.a4,
  }) async {
    if (images.isEmpty) throw ArgumentError('No decoded images to merge.');
    final pdf = pw.Document();

    for (final image in images) {
      final pdfImage = pw.ImageImage(image);

      pdf.addPage(
        pw.Page(
          pageFormat: pageFormat,
          margin: const pw.EdgeInsets.all(20),
          build: (pw.Context context) {
            return pw.Center(child: pw.Image(pdfImage, fit: pw.BoxFit.contain));
          },
        ),
      );
    }

    final pdfBytes = await pdf.save();
    return await StorageService().saveConvertedFile(
      originalName: originalName,
      targetExtension: 'pdf',
      bytes: pdfBytes,
      explicitDestinationPath: outputPath,
    );
  }
}
