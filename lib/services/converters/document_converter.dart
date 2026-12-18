import 'dart:convert';
import 'dart:io';
import 'package:archive/archive.dart';
import 'package:pdf/pdf.dart';
import 'package:pdf/widgets.dart' as pw;
import 'package:xml/xml.dart';
import '../../core/platform/platform_detector.dart';
import '../../core/utils/file_utils.dart';
import '../../models/edit_options.dart';
import '../storage_service.dart';
import '../office_bridge.dart';
import '../pdf/pdf_text.dart';
import 'base_converter.dart';

class DocumentConverter extends BaseConverter {
  static const docxFallbackNotice =
      'Built-in DOCX conversion preserves text and basic tables. Use local LibreOffice to retain images and document layout.';

  @override
  String get name => 'Document Conversion Engine (Android & Windows)';

  @override
  List<String> get supportedSourceFormats => [
    'docx',
    'doc',
    'odt',
    'rtf',
    'txt',
  ];

  @override
  List<String> get supportedTargetFormats => ['pdf', 'txt'];

  @override
  Future<File> convert({
    required File sourceFile,
    required String targetFormat,
    ImageEditOptions? imageOptions,
    PdfEditOptions? pdfOptions,
    String? outputPath,
    void Function(double progress)? onProgress,
  }) async {
    final cleanExt = FileUtils.getExtension(sourceFile.path);
    final cleanTarget = targetFormat.replaceAll('.', '').toLowerCase();
    final originalName = FileUtils.getBaseNameWithoutExtension(sourceFile.path);

    if (!supportedTargetFormats.contains(cleanTarget))
      throw ArgumentError('Unsupported document output .$cleanTarget.');
    await OfficeBridge.validate(sourceFile);
    onProgress?.call(0.1);
    final capabilities = await PlatformDetector.detect();

    // Text extraction and plain text layout need no external engine.
    if (cleanTarget == 'txt') {
      return _convertToPlainText(
        sourceFile,
        originalName,
        outputPath: outputPath,
      );
    }
    if (cleanExt == 'txt') {
      return _convertPlainTextToPdf(
        sourceFile,
        originalName,
        outputPath: outputPath,
      );
    }
    if (capabilities.hasLibreOfficeCLI) {
      return OfficeBridge.convert(
        source: sourceFile,
        target: 'pdf:writer_pdf_Export',
        outputPath: outputPath,
      );
    }

    // Strategy 2: Pure Dart Engine (Standard on Android & Fallback on Windows)
    onProgress?.call(0.4);

    if (cleanExt == 'docx') {
      stderr.writeln(docxFallbackNotice);
      return await _convertDocxToPdf(
        sourceFile,
        originalName,
        outputPath: outputPath,
        onProgress: onProgress,
      );
    }

    throw Exception(
      'Format .$cleanExt to .$cleanTarget requires LibreOffice on Desktop or is not supported by the offline parser.',
    );
  }

  /// Converts DOCX to PDF by parsing the OpenXML structure directly in Dart
  Future<File> _convertDocxToPdf(
    File sourceFile,
    String originalName, {
    String? outputPath,
    void Function(double progress)? onProgress,
  }) async {
    onProgress?.call(0.5);
    final body = await _readWordBody(sourceFile);
    final namespace = body.name.namespaceUri;
    PdfText.requireBasicFont(
      body
          .findAllElements('t', namespace: namespace)
          .map((e) => e.innerText)
          .join(),
    );

    onProgress?.call(0.7);
    final pdf = pw.Document();
    final List<pw.Widget> contentWidgets = [];

    for (final child in _wordBlocks(body, namespace)) {
      if (child.name.local == 'p') {
        contentWidgets.addAll(_parseParagraph(child, namespace));
      } else {
        final table = _parseTable(child, namespace);
        if (table != null)
          contentWidgets.addAll([table, pw.SizedBox(height: 10)]);
      }
    }

    if (contentWidgets.isEmpty) {
      contentWidgets.add(
        pw.Text(
          'Empty Document',
          style: const pw.TextStyle(color: PdfColors.grey),
        ),
      );
    }

    onProgress?.call(0.85);
    pdf.addPage(
      pw.MultiPage(
        pageFormat: PdfPageFormat.a4,
        margin: const pw.EdgeInsets.all(36),
        build: (pw.Context context) => contentWidgets,
      ),
    );

    final pdfBytes = await pdf.save();
    onProgress?.call(0.95);

    return await StorageService().saveConvertedFile(
      originalName: originalName,
      targetExtension: 'pdf',
      bytes: pdfBytes,
      explicitDestinationPath: outputPath,
    );
  }

  Future<XmlElement> _readWordBody(File file) async {
    final archive = ZipDecoder().decodeBytes(await file.readAsBytes());
    final part = archive.findFile('word/document.xml');
    if (part == null)
      throw const FormatException('Invalid DOCX: missing word/document.xml.');
    final root = XmlDocument.parse(
      utf8.decode(part.content as List<int>),
    ).rootElement;
    final body = root
        .findElements('body', namespace: root.name.namespaceUri)
        .firstOrNull;
    if (root.name.local != 'document' || body == null) {
      throw const FormatException('Invalid DOCX: missing Word document body.');
    }
    return body;
  }

  Iterable<XmlElement> _wordBlocks(XmlElement parent, String? namespace) sync* {
    for (final child in parent.childElements.where(
      (element) => element.name.namespaceUri == namespace,
    )) {
      switch (child.name.local) {
        case 'p' || 'tbl':
          yield child;
        case 'sdt' || 'sdtContent' || 'customXml' || 'ins':
          yield* _wordBlocks(child, namespace);
      }
    }
  }

  String _runText(XmlElement element) => switch (element.name.local) {
    't' => element.innerText,
    'tab' => '    ',
    'br' || 'cr' => '\n',
    'noBreakHyphen' => '-',
    _ => '',
  };

  bool _wordFlag(XmlElement? properties, String key, String? namespace) {
    final option = properties
        ?.findElements(key, namespace: namespace)
        .firstOrNull;
    return option != null &&
        !{
          '0',
          'false',
          'off',
        }.contains(option.getAttribute('val', namespace: namespace));
  }

  Iterable<pw.Widget> _parseParagraph(
    XmlElement paragraph,
    String? namespace,
  ) sync* {
    final properties = paragraph
        .findElements('pPr', namespace: namespace)
        .firstOrNull;
    if (_wordFlag(properties, 'pageBreakBefore', namespace)) yield pw.NewPage();
    var spans = <pw.InlineSpan>[];
    pw.Widget richText() => pw.RichText(
      text: pw.TextSpan(children: spans),
      overflow: pw.TextOverflow.span,
    );
    for (final run in paragraph.findAllElements('r', namespace: namespace)) {
      final properties = run
          .findElements('rPr', namespace: namespace)
          .firstOrNull;
      final style = pw.TextStyle(
        fontWeight: _wordFlag(properties, 'b', namespace)
            ? pw.FontWeight.bold
            : pw.FontWeight.normal,
        fontStyle: _wordFlag(properties, 'i', namespace)
            ? pw.FontStyle.italic
            : pw.FontStyle.normal,
        fontSize: 11,
      );
      for (final element in run.childElements.where(
        (node) => node.name.namespaceUri == namespace,
      )) {
        if (element.name.local == 'br' &&
            element.getAttribute('type', namespace: namespace) == 'page') {
          if (spans.isNotEmpty) yield richText();
          spans = [];
          yield pw.NewPage();
        } else {
          final text = _runText(element);
          if (text.isNotEmpty) spans.add(pw.TextSpan(text: text, style: style));
        }
      }
    }
    if (spans.isNotEmpty) yield richText();
    yield pw.SizedBox(height: 6);
  }

  String _paragraphText(XmlElement paragraph, String? namespace) => paragraph
      .findAllElements('r', namespace: namespace)
      .expand((run) => run.childElements)
      .where((element) => element.name.namespaceUri == namespace)
      .map(_runText)
      .join();

  pw.Widget? _parseTable(XmlElement table, String? namespace) {
    final rows = table.findElements('tr', namespace: namespace);
    final List<List<String>> tableData = [];

    for (final row in rows) {
      final cells = row.findElements('tc', namespace: namespace);
      final List<String> rowData = [];
      for (final cell in cells) {
        final cellText = cell
            .findAllElements('p', namespace: namespace)
            .map((paragraph) => _paragraphText(paragraph, namespace))
            .join('\n');
        rowData.add(cellText.trim());
      }
      if (rowData.isNotEmpty) {
        tableData.add(rowData);
      }
    }

    if (tableData.isEmpty) return null;

    return pw.TableHelper.fromTextArray(
      data: tableData,
      border: pw.TableBorder.all(color: PdfColors.grey400, width: 0.5),
      cellPadding: const pw.EdgeInsets.symmetric(horizontal: 6, vertical: 4),
      cellStyle: const pw.TextStyle(fontSize: 10),
      headerStyle: pw.TextStyle(fontSize: 10, fontWeight: pw.FontWeight.bold),
    );
  }

  /// Converts plain text to PDF
  Future<File> _convertPlainTextToPdf(
    File sourceFile,
    String originalName, {
    String? outputPath,
  }) async {
    final content = await FileUtils.readLocalText(sourceFile);
    if (PdfText.needsUnicodeFont(content)) {
      return OfficeBridge.convert(
        source: sourceFile,
        target: 'pdf:writer_pdf_Export',
        outputPath: outputPath,
      );
    }
    final lines = content.split('\n');

    final pdf = pw.Document();
    pdf.addPage(
      pw.MultiPage(
        pageFormat: PdfPageFormat.a4,
        margin: const pw.EdgeInsets.all(36),
        build: (pw.Context context) => [
          for (final line in lines)
            pw.Padding(
              padding: const pw.EdgeInsets.only(bottom: 4),
              child: pw.Text(
                line,
                style: const pw.TextStyle(fontSize: 10, lineSpacing: 1.4),
              ),
            ),
        ],
      ),
    );

    final pdfBytes = await pdf.save();
    return await StorageService().saveConvertedFile(
      originalName: originalName,
      targetExtension: 'pdf',
      bytes: pdfBytes,
      explicitDestinationPath: outputPath,
    );
  }

  /// Extracts text from document
  Future<File> _convertToPlainText(
    File sourceFile,
    String originalName, {
    String? outputPath,
  }) async {
    final ext = FileUtils.getExtension(sourceFile.path);
    String extracted = '';

    if (ext == 'docx') {
      final body = await _readWordBody(sourceFile);
      final namespace = body.name.namespaceUri;
      final paragraphs = body.findAllElements('p', namespace: namespace);
      final buffer = StringBuffer();
      for (final p in paragraphs) {
        final line = _paragraphText(p, namespace);
        if (line.isNotEmpty) buffer.writeln(line);
      }
      extracted = buffer.toString();
    } else if (ext == 'odt') {
      final archive = ZipDecoder().decodeBytes(await sourceFile.readAsBytes());
      final content = archive.findFile('content.xml')!;
      final xml = XmlDocument.parse(utf8.decode(content.content as List<int>));
      extracted = xml.descendants
          .whereType<XmlElement>()
          .where((e) => e.name.local == 'p' || e.name.local == 'h')
          .map((e) => e.innerText)
          .join('\n');
    } else if (ext == 'txt') {
      return StorageService().saveFromFile(
        source: sourceFile,
        originalName: originalName,
        targetExtension: 'txt',
        explicitDestinationPath: outputPath,
      );
    } else {
      return OfficeBridge.convert(
        source: sourceFile,
        target: 'txt:Text (encoded):UTF8',
        outputPath: outputPath,
      );
    }

    return await StorageService().saveConvertedFile(
      originalName: originalName,
      targetExtension: 'txt',
      bytes: utf8.encode(extracted),
      explicitDestinationPath: outputPath,
    );
  }
}
