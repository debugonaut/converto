import 'dart:convert';
import 'dart:io';

import 'package:converto/models/gui/tool_definition.dart';
import 'package:converto/services/gui/gui_executor.dart';
import 'package:converto/services/pdf/pdf_engine.dart';

/// Drives the same batch executor as the desktop Compress PDF workspace.
Future<void> main() async {
  try {
    await for (final line
        in stdin.transform(utf8.decoder).transform(const LineSplitter())) {
      final request = jsonDecode(line) as Map<String, dynamic>;
      final folder = Directory(request['directory'] as String);
      final inputs = List<String>.from(request['inputs'] as List);
      final result = <String, Object?>{};
      final clock = Stopwatch()..start();
      var cancelled = false;
      try {
        final batch = await GuiExecutor.run(
          GuiRequest(
            tool: ToolId.compress,
            paths: inputs,
            outputDirectory: folder.path,
            outputName: request['outputName'] as String?,
            options: {'level': request['level']},
          ),
          isCancelled: () => cancelled,
          onProgress: (progress, _) {
            if (request['cancel'] == true && progress >= 0.4) cancelled = true;
          },
        );
        result.addAll({
          'outputs': batch.outputs,
          'sources': batch.sourcePaths,
          'details': batch.details,
          'metrics': batch.metrics.toMap(),
        });
      } on GuiCancelled {
        result['cancelled'] = true;
      } catch (error) {
        result['error'] = PdfEngine.errorMessage(error);
      }
      result['files'] = folder.existsSync()
          ? folder.listSync().map((entry) => entry.path).toList()
          : <String>[];
      result['ms'] = clock.elapsedMilliseconds;
      stdout.writeln(jsonEncode(result));
    }
  } finally {
    await PdfEngine.dispose();
  }
}
