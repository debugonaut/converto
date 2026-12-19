import 'dart:convert';
import 'dart:io';

import 'package:converto/models/gui/tool_definition.dart';
import 'package:converto/services/gui/gui_executor.dart';
import 'package:converto/services/pdf/pdf_engine.dart';

Future<void> main() async {
  final data = jsonDecode(await stdin.transform(utf8.decoder).join()) as Map;
  try {
    final result = await GuiExecutor.run(
      GuiRequest(
        tool: ToolId.convert,
        paths: List<String>.from(data['paths'] as List),
        outputDirectory: data['directory'] as String,
        outputName: data['name'] as String?,
        options: Map<String, Object>.from(data['options'] as Map),
      ),
    );
    stdout.writeln(
      jsonEncode({'outputs': result.outputs, 'details': result.details}),
    );
  } catch (error) {
    stderr.writeln(PdfEngine.errorMessage(error));
    exitCode = 1;
  } finally {
    await PdfEngine.dispose();
  }
}
