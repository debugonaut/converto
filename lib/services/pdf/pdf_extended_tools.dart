import 'dart:io';
import 'dart:math' as math;
import 'package:image/image.dart' as img;
import 'package:path/path.dart' as p;
import 'package:pdf_manipulator/io.dart';
import 'package:pdf_manipulator/pdf_manipulator.dart';
import '../../models/pdf_layout_options.dart';
import '../storage_service.dart';
import 'pdf_engine.dart';
import 'page_number_bridge.dart';

/// Small adapters for local operations not exposed by the original app.
class PdfExtendedTools {
  static Future<File> _destination(File source, String path) async {
    if (p.equals(
      p.normalize(source.absolute.path),
      p.normalize(File(path).absolute.path),
    ))
      throw ArgumentError(
        'Choose a new output file; the source must stay unchanged.',
      );
    return File(path);
  }

  static Future<void> _save(PdfEditor editor, File output) =>
      StorageService.writeAtomically(output, (temporary) async {
        final sink = await FileSink.create(temporary);
        try {
          await editor.save(
            sink,
            options: const PdfSaveOptions.fullRewrite(
              compress: true,
              garbageCollect: true,
            ),
          );
        } finally {
          await sink.close();
        }
      });
  static Future<File> clean({
    required File sourceFile,
    required String outputPath,
    bool metadata = true,
    bool javascript = true,
    bool attachments = true,
    String? password,
  }) async {
    if (!metadata && !javascript && !attachments)
      throw ArgumentError('Choose at least one kind of content to remove.');
    final output = await _destination(sourceFile, outputPath), pdf = Pdf();
    try {
      final editor = await pdf.edit(FileSource(sourceFile), password: password);
      try {
        // The native rewrite does not automatically carry the source Info
        // dictionary. Keep the supported fields when metadata is unselected.
        if (!metadata) {
          final doc = await pdf.open(
            FileSource(sourceFile),
            password: password,
          );
          try {
            if (doc.title?.isNotEmpty ?? false)
              await editor.setTitle(doc.title!);
            if (doc.author?.isNotEmpty ?? false)
              await editor.setAuthor(doc.author!);
            if (doc.subject?.isNotEmpty ?? false)
              await editor.setSubject(doc.subject!);
            if (doc.producer?.isNotEmpty ?? false)
              await editor.setProducer(doc.producer!);
            if (doc.creationDate?.isNotEmpty ?? false)
              await editor.setCreationDate(doc.creationDate!);
          } finally {
            await doc.dispose();
          }
        }
        await editor.sanitize(
          PdfSanitizeOptions(
            metadata: metadata,
            javascript: javascript,
            embeddedFiles: attachments,
          ),
        );
        await _save(editor, output);
      } finally {
        await editor.dispose();
      }
    } finally {
      await pdf.dispose();
    }
    return output;
  }

  static Future<File> flatten({
    required File sourceFile,
    required String outputPath,
    bool forms = true,
    bool annotations = true,
    String? password,
  }) async {
    if (!forms && !annotations)
      throw ArgumentError('Choose forms, annotations or both to flatten.');
    final output = await _destination(sourceFile, outputPath), pdf = Pdf();
    try {
      final doc = await pdf.open(FileSource(sourceFile), password: password);
      try {
        if (forms || annotations) {
          for (final field in await doc.formFields) {
            if (field.type == PdfFormFieldType.unknown)
              throw ArgumentError(
                'This PDF contains an unsupported form field. Its appearance cannot be safely flattened.',
              );
            final value = field.value;
            if (value is PdfTextValue && value.text.runes.any((r) => r > 255))
              throw ArgumentError(
                'Flattening non-Latin form values needs a bundled fallback font; keep this form interactive for now.',
              );
          }
        }
      } finally {
        await doc.dispose();
      }
      final editor = await pdf.edit(FileSource(sourceFile), password: password);
      try {
        if (forms) await editor.flattenForms();
        if (annotations) await editor.flattenAnnotations();
        await _save(editor, output);
      } finally {
        await editor.dispose();
      }
    } finally {
      await pdf.dispose();
    }
    return output;
  }

  static Future<List<File>> extractImages({
    required File sourceFile,
    required String outputDirectory,
    void Function(double)? onProgress,
    Future<void> Function()? checkpoint,
  }) async {
    final pdf = Pdf(), outputs = <File>[];
    await Directory(outputDirectory).create(recursive: true);
    try {
      final doc = await pdf.open(FileSource(sourceFile));
      try {
        for (var page = 0; page < doc.pageCount; page++) {
          await checkpoint?.call();
          var index = 0;
          await for (final image in doc.extractImages(
            pages: PdfPages.single(page),
          )) {
            await checkpoint?.call();
            final decoded = img.decodeImage(image.data);
            if (decoded == null)
              throw ArgumentError(
                'An embedded image uses an unsupported encoding. Export rendered pages instead.',
              );
            final bytes = image.data;
            final ext = bytes.length > 2 && bytes[0] == 255 && bytes[1] == 216
                ? 'jpg'
                : bytes.length > 8 && bytes[0] == 137 && bytes[1] == 80
                ? 'png'
                : null;
            if (ext == null)
              throw ArgumentError(
                'An embedded image cannot be exported with its original encoding. Export rendered pages instead.',
              );
            final file = File(
              p.join(
                outputDirectory,
                'page_${(page + 1).toString().padLeft(4, '0')}_image_${(++index).toString().padLeft(3, '0')}.$ext',
              ),
            );
            await file.writeAsBytes(bytes, flush: true);
            outputs.add(file);
          }
          onProgress?.call((page + 1) / doc.pageCount);
        }
      } finally {
        await doc.dispose();
      }
      if (outputs.isEmpty)
        throw ArgumentError(
          'No embedded images were found. Use rendered pages for text or vector PDFs.',
        );
      return outputs;
    } catch (_) {
      for (final file in outputs) {
        if (await file.exists()) await file.delete();
      }
      rethrow;
    } finally {
      await pdf.dispose();
    }
  }

  static Future<File> imageWatermark({
    required File sourceFile,
    required File imageFile,
    required String outputPath,
    double opacity = .25,
    PdfLayoutOptions layout = const PdfLayoutOptions(),
    void Function(double)? onProgress,
  }) async {
    layout.validate();
    if (!opacity.isFinite || opacity < 0 || opacity > 1)
      throw ArgumentError('Opacity must be between 0 and 1.');
    final image = img.decodeImage(await imageFile.readAsBytes());
    if (image == null)
      throw ArgumentError('Choose a readable JPG or PNG watermark image.');
    final output = await _destination(sourceFile, outputPath), pdf = Pdf();
    try {
      final doc = await pdf.open(FileSource(sourceFile));
      final infos = doc.pages;
      await doc.dispose();
      final selected = _pages(layout, infos.length),
          editor = await pdf.edit(FileSource(sourceFile));
      try {
        for (var i = 0; i < selected.length; i++) {
          final page = selected[i], rotation = infos[page].rotation;
          final box =
              await editor.pageCropBox(page) ?? await editor.pageMediaBox(page);
          final rotated = rotation == 90 || rotation == 270;
          final bounds = layout.imageBounds(
            rotated ? box.height : box.width,
            rotated ? box.width : box.height,
            image.width / image.height,
          );
          final l = bounds.left,
              t = bounds.top,
              w = bounds.width,
              h = bounds.height;
          final (x, y, width, height) = switch (rotation) {
            90 => (t, l, h, w),
            180 => (box.width - l - w, t, w, h),
            270 => (box.width - t - h, box.height - l - w, h, w),
            _ => (l, box.height - t - h, w, h),
          };
          final bitmap = rotation == 0
              ? image
              : img.copyRotate(image, angle: -rotation);
          await editor.addImageStamp(
            page,
            MemorySource(img.encodePng(bitmap)),
            rect: PdfRect(
              x: box.x + x,
              y: box.y + y,
              width: width,
              height: height,
            ),
            opacity: opacity,
          );
          onProgress?.call((i + 1) / selected.length);
        }
        await _save(editor, output);
      } finally {
        await editor.dispose();
      }
    } finally {
      await pdf.dispose();
    }
    return output;
  }

  static List<int> _pages(PdfLayoutOptions options, int total) {
    options.validate();
    return options.pages.trim().isEmpty
        ? List.generate(total, (i) => i)
        : PdfEngine.parsePageList(options.pages, total).toSet().toList();
  }

  static Future<File> textWatermark({
    required File sourceFile,
    required String outputPath,
    required String text,
    double opacity = .25,
    double angle = 45,
    double fontSize = 54,
    PdfLayoutOptions layout = const PdfLayoutOptions(),
    bool numbers = false,
    void Function(double)? onProgress,
  }) async {
    layout.validate();
    if ((!numbers && text.trim().isEmpty) ||
        !opacity.isFinite ||
        opacity < 0 ||
        opacity > 1 ||
        !angle.isFinite ||
        !fontSize.isFinite ||
        fontSize <= 0)
      throw ArgumentError('Enter valid text and watermark layout values.');
    final output = await _destination(sourceFile, outputPath), pdf = Pdf();
    late List<PdfPageInfo> infos;
    try {
      final doc = await pdf.open(FileSource(sourceFile));
      try {
        infos = doc.pages;
      } finally {
        await doc.dispose();
      }
    } finally {
      await pdf.dispose();
    }
    final selected = _pages(layout, infos.length);
    var fields = <double>[];
    await withPageNumberEditor(FileSource(sourceFile), (editor) async {
      for (var i = 0; i < selected.length; i++) {
        final page = selected[i], rotation = infos[page].rotation;
        final box = await editor.pageMediaBox(page);
        if (layout.margin * 2 >= math.min(box.width, box.height))
          throw ArgumentError('Margin must leave room on every selected page.');
        final corner = PdfLayoutOptions.positions.indexOf(layout.position) - 1;
        final mapped = corner < 0
            ? 0
            : switch (rotation) {
                90 => [2, 0, 3, 1][corner],
                180 => [3, 2, 1, 0][corner],
                270 => [1, 3, 0, 2][corner],
                _ => corner,
              };
        fields = corner < 0
            ? []
            : [mapped.toDouble(), layout.margin, layout.margin];
        await editor.addWatermark(
          page,
          numbers
              ? 'Page ${layout.startNumber + i} of ${layout.startNumber + selected.length - 1}'
              : text,
          style: PdfWatermarkStyle(
            fontSize: fontSize,
            opacity: opacity,
            rotation: angle + rotation,
          ),
          position: corner < 0
              ? const PdfWatermarkPosition.center()
              : PdfWatermarkPosition.corner(
                  PdfCorner.values[mapped],
                  marginX: layout.margin,
                  marginY: layout.margin,
                ),
        );
        onProgress?.call((i + 1) / selected.length);
      }
      await StorageService.writeAtomically(output, (temporary) async {
        final sink = await FileSink.create(temporary);
        try {
          await editor.save(sink);
        } finally {
          await sink.close();
        }
      });
    }, positionFields: () => fields);
    return output;
  }
}
