import { useState } from 'react';
import { Button } from '@astryxdesign/core/Button';
import { CodeDiff, splitUnifiedDiff } from '@astryxdesign/core/CodeDiff';
import { HStack } from '@astryxdesign/core/HStack';
import { Text } from '@astryxdesign/core/Text';
import { TextInput } from '@astryxdesign/core/TextInput';
import { VStack } from '@astryxdesign/core/VStack';

interface DiffReviewProps {
  diff: string;
  canDecide: boolean;
  isDryRun: boolean;
  onApprove: () => Promise<void>;
  onReject: (reason: string) => Promise<void>;
}

/** The agent's diff, one CodeDiff per file, and the person's decision on it. */
export function DiffReview({ diff, canDecide, isDryRun, onApprove, onReject }: DiffReviewProps) {
  const [reason, setReason] = useState('');
  const files = diff ? splitUnifiedDiff(diff) : [];

  return (
    <VStack gap={4}>
      {files.length === 0 ? (
        <Text color="secondary">The agents did not change any files</Text>
      ) : (
        files.map((file) => (
          <CodeDiff
            key={file.path ?? file.oldPath}
            source={file}
            changeIndicator="bars"
            maxHeight={480}
          />
        ))
      )}

      {canDecide && (
        <VStack gap={3}>
          <Text color="secondary">
            Nothing is committed until you decide.{' '}
            {isDryRun ? 'Approving records a dry-run PR.' : 'Approving opens a real pull request.'}
          </Text>
          <HStack gap={3} vAlign="end" wrap="wrap">
            <TextInput
              label="Reason to reject"
              value={reason}
              onChange={setReason}
              placeholder="Needed to reject"
              width={320}
            />
            <Button
              label="Reject"
              variant="destructive"
              isDisabled={!reason.trim()}
              clickAction={() => onReject(reason)}
            />
            <Button
              label={isDryRun ? 'Approve, dry run' : 'Approve and open PR'}
              variant="primary"
              clickAction={onApprove}
            />
          </HStack>
        </VStack>
      )}
    </VStack>
  );
}
