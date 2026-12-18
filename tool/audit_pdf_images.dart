import 'dart:convert';
import 'dart:io';

import 'package:converto/models/gui/tool_definition.dart';
import 'package:converto/services/gui/gui_executor.dart';
import 'package:converto/services/pdf/pdf_engine.dart';

Future<void> main() async {
  try {
    await for (final line
        in stdin.transform(utf8.decoder).transform(const LineSplitter())) {
      final request = jsonDecode(line) as Map<String, dynamic>;
      final result = <String, Object?>{};
      var cancelled = false;
      var progress = 0.0;
      try {
        final batch = await GuiExecutor.run(
          GuiRequest(
            tool: request['convert'] == true
                ? ToolId.convert
                : ToolId.pdfImages,
            paths: List<String>.from(request['inputs'] as List),
            outputDirectory: request['directory'] as String,
            outputName: request['outputName'] as String?,
            options: Map<String, Object>.from(request['options'] as Map),
          ),
          isCancelled: () => cancelled,
          onProgress: (value, _) {
            progress = value;
            if (request['cancel'] == true && value >= 0.2) cancelled = true;
          },
        );
        result['outputs'] = batch.outputs;
        result['sources'] = batch.sourcePaths;
        result['details'] = batch.details;
      } on GuiCancelled {
        result['cancelled'] = true;
      } catch (error) {
        result['error'] = PdfEngine.errorMessage(error);
      }
      result['progress'] = progress;
      stdout.writeln(jsonEncode(result));
    }
  } finally {
    await PdfEngine.dispose();
  }
}
