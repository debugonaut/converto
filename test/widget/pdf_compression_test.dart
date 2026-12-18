import 'dart:io';

import 'package:converto/core/theme/app_theme.dart';
import 'package:converto/models/gui/tool_definition.dart';
import 'package:converto/services/gui/gui_job_controller.dart';
import 'package:converto/services/pdf/pdf_engine.dart';
import 'package:converto/ui/screens/tool_workspace.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pdf/widgets.dart' as pw;

void main() {
  for (final valid in [true, false]) {
    testWidgets(
      valid
          ? 'Compress PDF runs a selected preset and reports the result size'
          : 'Compress PDF reports a broken input and saves no result',
      (tester) async {
        final scratch = Directory.systemTemp.createTempSync(
          'compress-pdf-test-',
        );
        addTearDown(() => scratch.deleteSync(recursive: true));
        final input = File('${scratch.path}/batch sheet.pdf');
        final results = Directory('${scratch.path}/results');
        final original = await tester.runAsync(() async {
          if (valid) {
            final document = pw.Document(compress: false);
            document.addPage(
              pw.Page(
                build: (_) => pw.Column(
                  children: List.generate(
                    20,
                    (_) => pw.Text('Searchable invoice 214'),
                  ),
                ),
              ),
            );
            await input.writeAsBytes(await document.save());
          } else {
            await input.writeAsString('Invalid PDF fixture');
          }
          return input.readAsBytes();
        });
        final job = GuiJobController();
        addTearDown(job.dispose);
        tester.view.physicalSize = const Size(1180, 840);
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.darkTheme,
            home: Scaffold(
              body: ToolWorkspace(
                tool: ToolDefinition.byId(ToolId.compress),
                paths: [input.path],
                job: job,
                outputDirectory: results.path,
                remember: false,
                onBack: () {},
                onPick: () async {},
                onChooseOutput: () async {},
                onPathsChanged: (_) {},
                onOpen: (_, {bool reveal = false}) async {},
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        if (valid) {
          final select = find.byType(DropdownButtonFormField<String>);
          await tester.ensureVisible(select);
          await tester.tap(select);
          await tester.pumpAndSettle();
          await tester.tap(find.text('Lossless').last);
          await tester.pumpAndSettle();
        }
        final run = find.byKey(const Key('run-tool'));
        await tester.ensureVisible(run);
        await tester.runAsync(() async {
          await tester.tap(run);
          final deadline = Stopwatch()..start();
          while (job.busy && deadline.elapsed < const Duration(seconds: 20)) {
            await Future<void>.delayed(const Duration(milliseconds: 20));
          }
        });
        await tester.pumpAndSettle();
        expect(job.busy, isFalse);
        expect(input.readAsBytesSync(), original);
        if (valid) {
          expect(job.error, isNull);
          expect(job.result!.outputs, hasLength(1));
          final output = File(job.result!.outputs.single);
          expect(output.lengthSync(), lessThan(input.lengthSync()));
          expect(find.textContaining('% smaller'), findsOneWidget);
          final text = await tester.runAsync(() async {
            try {
              return await PdfEngine.extractText(output);
            } finally {
              await PdfEngine.dispose();
            }
          });
          expect(text, contains('Searchable invoice 214'));
        } else {
          expect(job.result, isNull);
          expect(job.failedSource, input.path);
          expect(job.error, isNotEmpty);
          expect(results.existsSync() ? results.listSync() : [], isEmpty);
        }
        expect(tester.takeException(), isNull);
      },
    );
  }
}
