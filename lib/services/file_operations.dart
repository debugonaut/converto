import 'dart:io';

import '../core/constants/format_types.dart';
import '../core/utils/file_utils.dart';
import '../models/edit_options.dart';
import 'converters/base_converter.dart';
import 'converters/document_converter.dart';
import 'converters/image_converter.dart';
import 'converters/pdf_converter.dart';
import 'converters/presentation_converter.dart';
import 'converters/spreadsheet_converter.dart';
import 'pdf/pdf_engine.dart';
import 'history_service.dart';
import 'storage_service.dart';

/// Shared execution for argv, interactive commands and file drops.
class FileOperations {
  static final List<BaseConverter> converters = [
    ImageConverter(),
    DocumentConverter(),
    SpreadsheetConverter(),
    PresentationConverter(),
    PdfConverter(),
  ];

  static Future<File> convert({
    required File sourceFile,
    required String targetFormat,
    String? outputPath,
    int quality = 85,
    ImageEditOptions? imageOptions,
    bool recordHistory = true,
    void Function(double)? onProgress,
  }) async {
    if (!sourceFile.existsSync())
      throw ArgumentError('File not found: ${sourceFile.path}');
    if (quality < 1 || quality > 100)
      throw ArgumentError('Quality must be 1-100.');
    if (outputPath != null) {
      final destination = File(outputPath);
      if (await destination.exists() &&
          await _aliases(sourceFile, destination)) {
        throw ArgumentError(
          'Choose a conversion output path separate from the input file.',
        );
      }
    }
    final ext = FileUtils.getExtension(sourceFile.path);
    final target = targetFormat.replaceFirst(RegExp(r'^\.'), '').toLowerCase();
    final converter = converters
        .where((c) => c.canConvert(ext, target))
        .firstOrNull;
    if (converter == null)
      throw ArgumentError('Cannot convert .$ext to .$target.');
    final result = await converter.convert(
      sourceFile: sourceFile,
      targetFormat: target,
      outputPath: outputPath,
      imageOptions:
          imageOptions ?? ImageEditOptions(compressionQuality: quality),
      onProgress: onProgress,
    );
    if (recordHistory)
      await HistoryService().addRecord(
        HistoryItem(
          id: DateTime.now().microsecondsSinceEpoch.toString(),
          sourceName: FileUtils.getFileName(sourceFile.path),
          sourcePath: sourceFile.path,
          sourceFormat: ext,
          targetPath: result.path,
          targetFormat: target,
          fileSizeBytes: await result.length(),
          timestamp: DateTime.now(),
        ),
      );
    return result;
  }

  static bool canMerge(File file) {
    final category = FormatRegistry.getFormatInfo(
      FileUtils.getExtension(file.path),
    ).category;
    return category == FileCategory.image || category == FileCategory.pdf;
  }

  static Future<bool> _aliases(File source, File destination) async =>
      FileSystemEntity.identical(
        await source.resolveSymbolicLinks(),
        await destination.resolveSymbolicLinks(),
      );

  static Future<File> merge({
    required List<File> files,
    String? outputPath,
    void Function(double)? onProgress,
    Future<void> Function()? checkpoint,
  }) async {
    if (files.isEmpty) throw ArgumentError('Merge requires at least one file.');
    for (final f in files) {
      if (!f.existsSync() || !canMerge(f)) {
        throw ArgumentError(
          'Merge requires readable PDFs or images: ${f.path}',
        );
      }
    }
    final output = await StorageService().resolveOutputFile(
      originalName: 'merged',
      targetExtension: 'pdf',
      explicitDestinationPath: outputPath,
    );
    if (await output.exists()) {
      for (final source in files) {
        if (await _aliases(source, output)) {
          throw ArgumentError(
            'Choose a merge output path separate from the input files.',
          );
        }
      }
    }
    if (files.every((f) => FileUtils.getExtension(f.path) == 'pdf')) {
      return PdfEngine.merge(
        files: files,
        outputPath: output.path,
        onProgress: onProgress,
        checkpoint: checkpoint,
        preservePageFeatures: true,
      );
    }
    // Keep only one decoded image in memory and remove intermediates on failure.
    final temp = await Directory.systemTemp.createTemp('converto-merge-');
    try {
      final pdfs = <File>[];
      for (var i = 0; i < files.length; i++) {
        await checkpoint?.call();
        final source = files[i];
        if (FileUtils.getExtension(source.path) == 'pdf') {
          pdfs.add(source);
        } else {
          try {
            pdfs.add(
              await ImageConverter().convert(
                sourceFile: source,
                targetFormat: 'pdf',
                outputPath: '${temp.path}/$i.pdf',
              ),
            );
          } catch (error) {
            throw MergeInputFailure(source.path, PdfEngine.errorMessage(error));
          }
        }
        onProgress?.call((i + 1) / files.length * 0.4);
      }
      return await PdfEngine.merge(
        files: pdfs,
        outputPath: output.path,
        checkpoint: checkpoint,
        preservePageFeatures: true,
        onProgress: (p) => onProgress?.call(0.4 + p * 0.6),
      );
    } finally {
      await temp.delete(recursive: true);
    }
  }
}
