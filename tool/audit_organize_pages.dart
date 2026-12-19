import 'dart:convert';
import 'dart:io';

import 'package:converto/models/gui/tool_definition.dart';
import 'package:converto/services/gui/gui_executor.dart';
import 'package:converto/services/pdf/pdf_engine.dart';

Future<void> main() async {
  final data = jsonDecode(await stdin.transform(utf8.decoder).join()) as Map;
  var cancelled = false;
  try {
    final result = await GuiExecutor.run(
      GuiRequest(
        tool: ToolId.organize,
        paths: List<String>.from(data['paths'] as List),
        outputDirectory: data['directory'] as String,
        outputName: data['name'] as String?,
        options: Map<String, Object>.from(data['options'] as Map),
      ),
      onProgress: (progress, _) {
        if (data['cancel'] == true && progress > .15) cancelled = true;
      },
      isCancelled: () => cancelled,
    );
    stdout.writeln(
      jsonEncode({'outputs': result.outputs, 'details': result.details}),
    );
  } on GuiCancelled {
    stderr.writeln('Organize cancelled.');
    exitCode = 2;
  } catch (error) {
    stderr.writeln(PdfEngine.errorMessage(error));
    exitCode = 1;
  } finally {
    await PdfEngine.dispose();
  }
}
